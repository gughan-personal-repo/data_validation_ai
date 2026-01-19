"""Orchestrator Agent - Central coordinator for validation workflows.

Coordinates validation runs, delegates to skills, and makes pass/fail decisions.
Uses Gemini for reasoning about validation outcomes and generating insights.
"""

import logging
import uuid
from typing import Any

from data_valid_ai.constants import DEFAULT_BUDGET_USD, DEFAULT_GEMINI_MODEL
from data_valid_ai.models.rule import Rule, RuleLayer, RuleSeverity
from data_valid_ai.models.validation_result import ValidationResult, ValidationStatus
from data_valid_ai.models.violation import Violation
from data_valid_ai.tools.cost_estimation import estimate_cost
from data_valid_ai.tools.grain_identification import identify_grain
from data_valid_ai.tools.partition_validation import get_partition_stats, validate_partition_key
from data_valid_ai.tools.schema_validation import validate_schema
from data_valid_ai.tools.quality_check import run_quality_check, create_violation_from_result
from data_valid_ai.vertex.gemini_client import GeminiClient

logger = logging.getLogger(__name__)


class OrchestratorAgent:
    """Central orchestrator agent for data validation.
    
    Coordinates validation workflows across multiple skills and makes
    pass/fail decisions based on rule results. Uses Gemini LLM to
    summarize findings and provide actionable recommendations.
    
    Attributes:
        project: GCP project ID
        model_name: Gemini model to use for reasoning
        gemini: GeminiClient instance for LLM calls
        use_llm: Whether to use LLM for summary generation
    """
    
    def __init__(
        self,
        project: str,
        location: str = "us-central1",
        model_name: str = DEFAULT_GEMINI_MODEL,
        use_llm: bool = True,
    ) -> None:
        """Initialize the orchestrator.
        
        Args:
            project: GCP project ID
            location: GCP region for Vertex AI
            model_name: Gemini model name
            use_llm: Whether to enable LLM summaries
        """
        self.project = project
        self.model_name = model_name
        self.use_llm = use_llm
        
        # Initialize Gemini client for LLM reasoning
        if use_llm:
            self.gemini = GeminiClient(
                project=project,
                location=location,
                model_name=model_name,
            )
        else:
            self.gemini = None
    
    def validate_table(
        self,
        dataset: str,
        table: str,
        layer: str = "silver",
        rules: list[Rule] | None = None,
        budget_usd: float = DEFAULT_BUDGET_USD,
        auto_detect_keys: bool = True,
        auto_detect_grain: bool = True,
    ) -> ValidationResult:
        """Run full validation on a table.

        Args:
            dataset: BigQuery dataset
            table: Table name
            layer: Data layer (bronze/silver/gold)
            rules: Rules to execute (auto-loads from config if not provided)
            budget_usd: Cost budget for validation queries
            auto_detect_keys: Auto-generate rules from PK/FK constraints
            auto_detect_grain: Auto-detect table grain for context

        Returns:
            ValidationResult with all findings
        """
        run_id = str(uuid.uuid4())[:8]
        table_fqn = f"{self.project}.{dataset}.{table}"

        result = ValidationResult(
            run_id=run_id,
            table=table_fqn,
            layer=layer,
            status=ValidationStatus.PASSED,
            violations=[],
        )

        # Track passed rules for display
        result.metadata["passed_rules"] = []

        # Auto-load rules for the specified layer if not provided
        if rules is None:
            rules = self._load_default_rules(layer)

        # Auto-detect key constraints and generate validation rules
        if auto_detect_keys:
            key_rules = self._generate_key_rules(dataset, table)
            if key_rules:
                rules = list(rules) + key_rules
                result.metadata["auto_generated_rules"] = len(key_rules)

        # Auto-detect grain (what each row represents)
        if auto_detect_grain:
            try:
                grain_analysis = identify_grain(
                    self.project, dataset, table, use_llm=self.use_llm
                )
                result.metadata["grain_analysis"] = grain_analysis.model_dump()
                logger.info(
                    f"Detected grain for {table}: {grain_analysis.grain_columns} "
                    f"({grain_analysis.overall_confidence.value})"
                )
            except Exception as e:
                logger.warning(f"Grain detection failed for {table}: {e}")
                result.metadata["grain_analysis"] = None

        # Phase 1: Left-shift validation (pre-execution checks)
        left_shift_passed = self._run_left_shift_validation(
            dataset=dataset,
            table=table,
            result=result,
            budget_usd=budget_usd,
        )
        
        if not left_shift_passed:
            result.status = ValidationStatus.FAILED
            result.complete()
            return result
        
        # Phase 2: Quality validation
        if rules:
            self._run_quality_checks(
                dataset=dataset,
                table=table,
                rules=rules,
                result=result,
            )
        
        # Determine final status
        result.status = self._determine_status(result)
        result.complete()

        # Generate LLM summary if enabled
        if self.use_llm and self.gemini and result.violations:
            # Fetch schema and stats for enriched context
            schema_info = self._get_schema_for_summary(dataset, table)
            table_stats = self._get_table_stats_for_summary(dataset, table)
            # Include grain context if detected
            grain_context = result.metadata.get("grain_analysis")
            result.metadata["llm_summary"] = self._generate_summary(
                result,
                schema_info=schema_info,
                table_stats=table_stats,
                grain_context=grain_context,
            )

        return result
    
    def _load_default_rules(self, layer: str) -> list[Rule]:
        """Load default rules for the specified layer.
        
        Args:
            layer: Data layer (bronze/silver/gold)
            
        Returns:
            List of enabled rules for the layer
        """
        from pathlib import Path
        from data_valid_ai.config.loader import load_rules
        
        rules_dir = Path(__file__).parent.parent / "config" / "rules"
        rule_file = rules_dir / f"{layer}_rules.yaml"
        
        if rule_file.exists():
            try:
                rule_set = load_rules(rule_file)
                return rule_set.get_enabled_rules()
            except Exception as e:
                logger.warning(f"Failed to load rules from {rule_file}: {e}")
                return []
        return []
    
    def _generate_summary(
        self,
        result: ValidationResult,
        schema_info: list[dict] | None = None,
        table_stats: dict | None = None,
        grain_context: dict | None = None,
    ) -> str:
        """Generate an LLM-powered summary of validation results.

        Includes rich context for table-specific, actionable recommendations.

        Args:
            result: Validation result with violations
            schema_info: Optional table schema (columns, types)
            table_stats: Optional table statistics (row count, size)
            grain_context: Optional grain analysis (what each row represents)

        Returns:
            AI-generated summary with specific recommendations
        """
        if not self.gemini:
            return ""

        from data_valid_ai.constants import MAX_VIOLATIONS_FOR_LLM

        # Build enriched violations summary with all available context
        violations_summary = []
        for v in result.violations[:MAX_VIOLATIONS_FOR_LLM]:
            violation_data = {
                "rule_id": v.rule_id,
                "rule_name": v.rule_name,
                "severity": v.severity,
                "message": v.message,
                "column": v.column,
                "expected": v.expected,
                "actual": v.actual,
                "row_count": v.row_count,
            }

            # Include sample violating data if available
            if v.sample_values:
                violation_data["sample_violations"] = v.sample_values[:3]

            violations_summary.append(violation_data)

        # Build comprehensive context
        data = {
            "table": result.table,
            "layer": result.layer,
            "status": result.status.value,
            "rules_executed": result.rules_executed,
            "rules_passed": result.rules_passed,
            "rules_failed": result.rules_failed,
            "pass_rate_percent": result.pass_rate,
            "violations": violations_summary,
        }

        # Add schema context if available
        if schema_info:
            data["table_schema"] = [
                {
                    "column": s.get("column_name", s.get("name")),
                    "type": s.get("data_type", s.get("field_type")),
                    "nullable": s.get("is_nullable", s.get("mode")),
                }
                for s in schema_info[:20]  # Limit to avoid token overflow
            ]

        # Add table stats if available
        if table_stats:
            data["table_stats"] = {
                "total_rows": table_stats.get("total_rows"),
                "size_gb": table_stats.get("total_logical_bytes", 0) / (1024**3),
            }

        # Add grain context if available
        grain_info = ""
        if grain_context:
            grain_cols = grain_context.get("grain_columns", [])
            grain_type = grain_context.get("grain_type", "unknown")
            confidence = grain_context.get("overall_confidence", "unknown")
            if grain_cols:
                data["grain"] = {
                    "columns": grain_cols,
                    "type": grain_type,
                    "confidence": confidence,
                    "description": f"Each row represents a unique {grain_type} combination of: {', '.join(grain_cols)}",
                }
                grain_info = f"\nTable grain: Each row represents a unique {grain_type} combination of [{', '.join(grain_cols)}] (confidence: {confidence})."

        # Prompt for plain text output (no JSON)
        question = """Analyze these validation failures.

IMPORTANT: Return plain text only, NOT JSON. Use this exact format:

Summary
[2-3 sentences on what failed and business impact]

Root Causes
[For each violation, one line explaining the likely cause]

Fixes
[For each issue, show the BigQuery SQL to fix it]

Priority
[Which issues to fix first and why]

Use the exact table and column names. No placeholders."""

        context = f"""Table: {result.table} ({result.layer} layer){grain_info}
Return plain text with simple headers. Do NOT return JSON."""

        return self.gemini.analyze_data(
            data=data,
            question=question,
            context=context,
        )

    def _get_schema_for_summary(
        self,
        dataset: str,
        table: str,
    ) -> list[dict] | None:
        """Fetch table schema for LLM context.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            List of column definitions or None if fetch fails
        """
        try:
            from data_valid_ai.mcp import get_bigquery_mcp_client

            client = get_bigquery_mcp_client(project=self.project)
            return client.get_table_schema(dataset=dataset, table=table)
        except Exception as e:
            logger.debug(f"Failed to fetch schema for summary: {e}")
            return None

    def _get_table_stats_for_summary(
        self,
        dataset: str,
        table: str,
    ) -> dict | None:
        """Fetch table statistics for LLM context.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            Table stats dict or None if fetch fails
        """
        try:
            from data_valid_ai.mcp import get_bigquery_mcp_client

            client = get_bigquery_mcp_client(project=self.project)
            return client.get_table_storage_info(dataset=dataset, table=table)
        except Exception as e:
            logger.debug(f"Failed to fetch table stats for summary: {e}")
            return None

    def _generate_key_rules(
        self,
        dataset: str,
        table: str,
    ) -> list[Rule]:
        """Generate validation rules from detected key constraints.

        Fetches PK/FK constraints from BigQuery INFORMATION_SCHEMA and
        creates corresponding uniqueness and referential integrity rules.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            List of auto-generated Rule objects
        """
        try:
            from data_valid_ai.tools.schema_validation import (
                get_table_constraints,
                generate_key_validation_rules,
            )

            constraints = get_table_constraints(self.project, dataset, table)

            if not constraints.has_primary_key and not constraints.foreign_keys:
                logger.debug(f"No key constraints found for {dataset}.{table}")
                return []

            rule_defs = generate_key_validation_rules(
                self.project, dataset, table, constraints
            )

            # Convert rule definitions to Rule objects
            rules = []
            for rule_def in rule_defs:
                try:
                    rules.append(Rule(
                        id=rule_def["id"],
                        name=rule_def["name"],
                        description=rule_def["description"],
                        severity=RuleSeverity(rule_def["severity"]),
                        layer=RuleLayer.SILVER,  # Key rules apply to silver/gold
                        category=rule_def["category"],
                        sql_template=rule_def["sql_template"],
                        parameters=rule_def.get("parameters", {}),
                        enabled=True,
                        tags=["auto-generated", rule_def["source_constraint"]],
                    ))
                except Exception as e:
                    logger.warning(f"Failed to create rule from {rule_def['id']}: {e}")

            if rules:
                logger.info(
                    f"Auto-generated {len(rules)} key validation rules for {table}: "
                    f"PK={constraints.primary_key_columns}, "
                    f"FK={[fk['column'] for fk in constraints.foreign_keys]}"
                )

            return rules

        except Exception as e:
            logger.warning(f"Failed to generate key rules for {table}: {e}")
            return []

    def _run_left_shift_validation(
        self,
        dataset: str,
        table: str,
        result: ValidationResult,
        budget_usd: float,
    ) -> bool:
        """Run left-shift validation (cost, partition, schema).
        
        Returns True if validation passes, False if blocked.
        """
        table_fqn = f"{self.project}.{dataset}.{table}"
        
        # 1. Partition validation
        try:
            partition_result = validate_partition_key(
                self.project, dataset, table
            )
            result.rules_executed += 1
            
            if not partition_result["is_valid"]:
                result.violations.append(Violation(
                    rule_id="PART-001",
                    rule_name="Partition Key Validation",
                    severity="high",
                    table=table_fqn,
                    message=partition_result.get("recommendation", "Invalid partition configuration"),
                ))
                result.rules_failed += 1
            else:
                result.rules_passed += 1
                result.metadata["passed_rules"].append("Partition Key Validation")
        except Exception as e:
            result.violations.append(Violation(
                rule_id="PART-ERR",
                rule_name="Partition Validation Error",
                severity="medium",
                table=table_fqn,
                message=str(e),
            ))
        
        # 2. Partition stats (hot partition detection)
        try:
            stats = get_partition_stats(self.project, dataset, table)
            result.rules_executed += 1
            
            if not stats.is_valid:
                for issue in stats.issues:
                    result.violations.append(Violation(
                        rule_id="PART-003",
                        rule_name="Partition Health Check",
                        severity="medium",
                        table=table_fqn,
                        message=issue,
                    ))
                result.rules_failed += 1
            else:
                result.rules_passed += 1
                result.metadata["passed_rules"].append("Partition Health Check")
        except Exception as e:
            # Non-blocking but log for debugging
            logger.warning(f"Partition stats check failed for {table}: {e}")
        
        # Check for critical violations that should block
        has_critical = any(
            v.severity == RuleSeverity.CRITICAL.value for v in result.violations
        )
        
        return not has_critical
    
    def _run_quality_checks(
        self,
        dataset: str,
        table: str,
        rules: list[Rule],
        result: ValidationResult,
    ) -> None:
        """Execute quality check rules."""
        table_fqn = f"{self.project}.{dataset}.{table}"
        
        for rule in rules:
            if not rule.enabled:
                result.rules_skipped += 1
                continue
            
            # Check dependencies
            if rule.skip_if_failed:
                failed_rules = {v.rule_id for v in result.violations}
                if any(dep in failed_rules for dep in rule.skip_if_failed):
                    result.rules_skipped += 1
                    continue
            
            result.rules_executed += 1
            
            try:
                check_result = run_quality_check(
                    self.project, dataset, table, rule
                )
                
                if check_result.passed:
                    result.rules_passed += 1
                    # Track passed rule name
                    if "passed_rules" not in result.metadata:
                        result.metadata["passed_rules"] = []
                    result.metadata["passed_rules"].append(rule.name)
                else:
                    result.rules_failed += 1
                    violation = create_violation_from_result(
                        check_result, table_fqn, rule
                    )
                    if violation:
                        result.violations.append(violation)
                        
            except Exception as e:
                result.rules_failed += 1
                result.violations.append(Violation(
                    rule_id=rule.id,
                    rule_name=rule.name,
                    severity=rule.severity.value if hasattr(rule.severity, 'value') else str(rule.severity),
                    table=table_fqn,
                    message=f"Rule execution error: {e}",
                ))
    
    def _determine_status(self, result: ValidationResult) -> ValidationStatus:
        """Determine overall validation status."""
        if any(v.severity == RuleSeverity.CRITICAL.value for v in result.violations):
            return ValidationStatus.FAILED
        elif any(v.severity == RuleSeverity.HIGH.value for v in result.violations):
            return ValidationStatus.WARNING
        elif result.violations:
            return ValidationStatus.WARNING
        else:
            return ValidationStatus.PASSED
    
    def run_left_shift_gate(
        self,
        query: str,
        target_table: str,
        budget_usd: float = DEFAULT_BUDGET_USD,
    ) -> dict[str, Any]:
        """Run left-shift validation gate for a query.
        
        Args:
            query: SQL query to validate
            target_table: Target table FQN
            budget_usd: Cost budget
            
        Returns:
            Gate decision (PASS/WARN/FAIL) with details
        """
        decision = "PASS"
        issues: list[str] = []
        
        # Cost estimation
        try:
            cost = estimate_cost(query, self.project, budget_usd)
            
            if cost.recommendation == "REJECT":
                decision = "FAIL"
                issues.append(f"Cost ${cost.estimated_cost_usd:.4f} exceeds budget ${budget_usd}")
            elif cost.recommendation == "WARN":
                if decision != "FAIL":
                    decision = "WARN"
                issues.append(f"Cost ${cost.estimated_cost_usd:.4f} approaching budget ${budget_usd}")
        except Exception as e:
            issues.append(f"Cost estimation failed: {e}")
        
        return {
            "decision": decision,
            "target_table": target_table,
            "issues": issues,
            "proceed": decision != "FAIL",
        }
