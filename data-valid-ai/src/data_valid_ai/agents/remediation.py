"""Remediation Agent - Root cause analysis and fix suggestions.

Analyzes validation failures, identifies root causes, and generates
fix proposals for human approval. Uses Gemini LLM for intelligent analysis.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from data_valid_ai.models.violation import Violation
from data_valid_ai.vertex.gemini_client import GeminiClient


class ProposalStatus(str, Enum):
    """Status of a remediation proposal."""
    
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"
    FAILED = "failed"


@dataclass
class RemediationProposal:
    """A proposed fix for a validation violation."""
    
    id: str
    violation: Violation
    root_cause: str
    description: str
    fix_type: str  # sql, config, manual
    fix_sql: str | None
    impact_analysis: str
    risk_level: str  # low, medium, high
    status: ProposalStatus
    created_at: datetime
    approved_by: str | None = None
    applied_at: datetime | None = None


class RemediationAgent:
    """Agent for analyzing violations and suggesting fixes.
    
    Performs root cause analysis on validation failures and generates
    remediation proposals that require human approval before execution.
    Uses Gemini LLM for intelligent analysis and fix suggestions.
    
    Attributes:
        project: GCP project ID
        model_name: Gemini model to use for reasoning
        gemini: GeminiClient instance for LLM calls
        use_llm: Whether to use LLM for analysis
    """
    
    def __init__(
        self,
        project: str,
        location: str = "us-central1",
        model_name: str = "gemini-2.0-flash",
        use_llm: bool = True,
    ) -> None:
        """Initialize the remediation agent.
        
        Args:
            project: GCP project ID
            location: GCP region for Vertex AI
            model_name: Gemini model name
            use_llm: Whether to enable LLM analysis
        """
        self.project = project
        self.model_name = model_name
        self.use_llm = use_llm
        self._proposals: dict[str, RemediationProposal] = {}
        
        # Initialize Gemini client for LLM reasoning
        if use_llm:
            self.gemini = GeminiClient(
                project=project,
                location=location,
                model_name=model_name,
            )
        else:
            self.gemini = None
    
    def analyze_violation(self, violation: Violation) -> dict[str, Any]:
        """Analyze a violation to determine root cause.
        
        Args:
            violation: The violation to analyze
            
        Returns:
            Root cause analysis
        """
        # Pattern-based root cause analysis
        root_causes = []
        suggestions = []
        
        rule_id = violation.rule_id.upper()
        
        # Schema violations
        if "SCH" in rule_id:
            root_causes.append("Schema definition mismatch between source and target")
            suggestions.append("Review DDL changes in recent deployments")
            suggestions.append("Check for upstream schema changes")
        
        # Completeness violations
        elif "CMP" in rule_id or "NULL" in rule_id:
            root_causes.append("Missing or null data in required fields")
            suggestions.append("Check source system for missing data")
            suggestions.append("Review ETL transformations for null handling")
        
        # Uniqueness violations
        elif "UNQ" in rule_id or "DUP" in rule_id:
            root_causes.append("Duplicate records in dataset")
            suggestions.append("Review deduplication logic in Silver layer")
            suggestions.append("Check for duplicate source data")
        
        # Referential integrity
        elif "REF" in rule_id:
            root_causes.append("Foreign key references non-existent records")
            suggestions.append("Check load order of dependent tables")
            suggestions.append("Review orphan handling strategy")
        
        # Range/boundary violations
        elif "RNG" in rule_id:
            root_causes.append("Values outside expected boundaries")
            suggestions.append("Review business logic for range constraints")
            suggestions.append("Check for data type overflow")
        
        # Partition issues
        elif "PART" in rule_id:
            root_causes.append("Partition configuration or data distribution issue")
            suggestions.append("Review partition strategy")
            suggestions.append("Consider repartitioning historical data")
        
        # Default
        else:
            root_causes.append("Data quality issue detected")
            suggestions.append("Review recent changes to the data pipeline")
        
        return {
            "violation_id": violation.rule_id,
            "table": violation.table,
            "root_causes": root_causes,
            "suggestions": suggestions,
            "severity": violation.severity,
            "requires_investigation": violation.severity in ("critical", "high"),
        }
    
    def generate_fix_proposal(
        self,
        violation: Violation,
    ) -> RemediationProposal:
        """Generate a remediation proposal for a violation.
        
        Args:
            violation: The violation to fix
            
        Returns:
            RemediationProposal (requires human approval)
        """
        import uuid
        
        analysis = self.analyze_violation(violation)
        
        # Generate fix based on violation type
        fix_sql = None
        fix_type = "manual"
        risk_level = "low"
        
        rule_id = violation.rule_id.upper()
        
        # Null handling fix
        if "NULL" in rule_id and violation.column:
            fix_sql = f"""
-- WARNING: Review before executing
-- This will update null values to a default

UPDATE `{violation.table}`
SET {violation.column} = 'UNKNOWN'  -- Replace with appropriate default
WHERE {violation.column} IS NULL;
"""
            fix_type = "sql"
            risk_level = "high"
        
        # Duplicate removal fix
        elif "DUP" in rule_id or "UNQ" in rule_id:
            fix_sql = f"""
-- WARNING: Review before executing
-- This creates a deduplicated version of the table

CREATE OR REPLACE TABLE `{violation.table}` AS
SELECT DISTINCT *
FROM `{violation.table}`;
"""
            fix_type = "sql"
            risk_level = "high"
        
        # Use LLM to generate fix for other cases
        elif self.use_llm and self.gemini:
            violation_dict = {
                "rule_id": violation.rule_id,
                "rule_name": violation.rule_name,
                "severity": violation.severity,
                "table": violation.table,
                "column": violation.column,
                "message": violation.message,
                "row_count": violation.row_count,
            }
            
            llm_suggestion = self.gemini.suggest_fix(violation_dict)
            
            if llm_suggestion.get("fix_sql"):
                fix_sql = llm_suggestion["fix_sql"]
                fix_type = "sql"
            else:
                fix_type = "manual"
            
            risk_level = llm_suggestion.get("risk_level", "high")
            
            # Update analysis with LLM insights
            if llm_suggestion.get("root_cause"):
                analysis["root_causes"].insert(0, llm_suggestion["root_cause"])
            if llm_suggestion.get("fix_approach"):
                analysis["suggestions"].insert(0, llm_suggestion["fix_approach"])
        
        # Generate impact analysis
        impact = self._analyze_impact(violation, fix_type)
        
        proposal = RemediationProposal(
            id=str(uuid.uuid4())[:8],
            violation=violation,
            root_cause=analysis["root_causes"][0] if analysis["root_causes"] else "Unknown",
            description=f"Fix for {violation.rule_name}: {violation.message}",
            fix_type=fix_type,
            fix_sql=fix_sql,
            impact_analysis=impact,
            risk_level=risk_level,
            status=ProposalStatus.PENDING,
            created_at=datetime.now(timezone.utc),
        )
        
        self._proposals[proposal.id] = proposal
        return proposal
    
    def _analyze_impact(self, violation: Violation, fix_type: str) -> str:
        """Analyze the impact of applying a fix."""
        if fix_type == "manual":
            return "Manual investigation required. No automated fix available."
        
        impact_lines = [
            f"Table: {violation.table}",
            f"Affected rows: {violation.row_count or 'Unknown'}",
        ]
        
        if violation.severity == "critical":
            impact_lines.append("⚠️ HIGH IMPACT: This is a critical violation")
        
        return "\n".join(impact_lines)
    
    def approve_proposal(self, proposal_id: str, approved_by: str) -> bool:
        """Mark a proposal as approved (human-in-the-loop).
        
        Args:
            proposal_id: ID of the proposal
            approved_by: Username of approver
            
        Returns:
            True if approved, False if not found
        """
        if proposal_id not in self._proposals:
            return False
        
        proposal = self._proposals[proposal_id]
        proposal.status = ProposalStatus.APPROVED
        proposal.approved_by = approved_by
        return True
    
    def reject_proposal(self, proposal_id: str, reason: str = "") -> bool:
        """Mark a proposal as rejected.
        
        Args:
            proposal_id: ID of the proposal
            reason: Rejection reason
            
        Returns:
            True if rejected, False if not found
        """
        if proposal_id not in self._proposals:
            return False
        
        proposal = self._proposals[proposal_id]
        proposal.status = ProposalStatus.REJECTED
        return True
    
    def apply_proposal(self, proposal_id: str) -> dict[str, Any]:
        """Apply an approved proposal.
        
        Args:
            proposal_id: ID of the proposal
            
        Returns:
            Execution result
            
        Raises:
            ValueError: If proposal is not approved
        """
        if proposal_id not in self._proposals:
            return {"success": False, "error": "Proposal not found"}
        
        proposal = self._proposals[proposal_id]
        
        if proposal.status != ProposalStatus.APPROVED:
            return {
                "success": False,
                "error": f"Proposal must be approved first. Current status: {proposal.status.value}",
            }
        
        if proposal.fix_type != "sql" or not proposal.fix_sql:
            return {
                "success": False,
                "error": "No SQL fix available. Manual remediation required.",
            }
        
        # Execute the fix
        try:
            from google.cloud import bigquery
            
            client = bigquery.Client(project=self.project)
            client.query(proposal.fix_sql).result()
            
            proposal.status = ProposalStatus.APPLIED
            proposal.applied_at = datetime.now(timezone.utc)
            
            return {
                "success": True,
                "proposal_id": proposal_id,
                "applied_at": proposal.applied_at.isoformat(),
            }
        except Exception as e:
            proposal.status = ProposalStatus.FAILED
            return {
                "success": False,
                "error": str(e),
            }
    
    def get_pending_proposals(self) -> list[RemediationProposal]:
        """Get all pending proposals awaiting approval."""
        return [
            p for p in self._proposals.values()
            if p.status == ProposalStatus.PENDING
        ]
