"""Quality check tool for executing validation rules.

Executes SQL-based validation rules against BigQuery tables
and collects violations.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any

from google.cloud import bigquery

from data_valid_ai.constants import MAX_SAMPLE_VIOLATIONS
from data_valid_ai.models.rule import Rule
from data_valid_ai.models.violation import Violation

logger = logging.getLogger(__name__)

# Valid identifier pattern for BigQuery (project, dataset, table, column names)
_VALID_IDENTIFIER = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')
_VALID_PROJECT_ID = re.compile(r'^[a-z][a-z0-9-]*[a-z0-9]$')


def _validate_identifier(value: str, name: str) -> None:
    """Validate that a value is a safe BigQuery identifier.

    Args:
        value: The identifier value to validate
        name: Name of the parameter (for error messages)

    Raises:
        ValueError: If the identifier is invalid
    """
    if not value:
        raise ValueError(f"{name} cannot be empty")
    if not _VALID_IDENTIFIER.match(value):
        raise ValueError(
            f"Invalid {name}: '{value}'. Must start with letter/underscore, "
            "contain only alphanumeric characters and underscores."
        )


def _validate_project_id(project: str) -> None:
    """Validate GCP project ID format.

    Args:
        project: The project ID to validate

    Raises:
        ValueError: If the project ID is invalid
    """
    if not project:
        raise ValueError("Project ID cannot be empty")
    # Project IDs can also contain colons for domain-scoped projects
    if ':' in project:
        parts = project.split(':')
        if len(parts) != 2:
            raise ValueError(f"Invalid project ID format: '{project}'")
        return
    if not _VALID_PROJECT_ID.match(project) and not _VALID_IDENTIFIER.match(project):
        raise ValueError(
            f"Invalid project ID: '{project}'. Must be lowercase alphanumeric with hyphens."
        )


@dataclass
class QualityCheckResult:
    """Result of a quality check."""
    
    rule_id: str
    passed: bool
    metric_value: float | None
    threshold: float | None
    violation_count: int
    sample_violations: list[dict[str, Any]]
    error: str | None = None


def _validate_rule_parameters(parameters: dict[str, Any]) -> None:
    """Validate rule parameters to prevent SQL injection.

    Args:
        parameters: Rule parameters to validate

    Raises:
        ValueError: If any parameter contains unsafe values
    """
    unsafe_patterns = [
        r';\s*--',  # SQL comment after semicolon
        r';\s*drop\s',  # DROP statement
        r';\s*delete\s',  # DELETE statement
        r';\s*truncate\s',  # TRUNCATE statement
        r';\s*update\s',  # UPDATE statement
        r';\s*insert\s',  # INSERT statement
        r'\bunion\s+select\b',  # UNION injection
        r'/\*.*\*/',  # Block comments
    ]

    for key, value in parameters.items():
        if not isinstance(value, (str, int, float, bool)):
            continue
        str_value = str(value).lower()
        for pattern in unsafe_patterns:
            if re.search(pattern, str_value, re.IGNORECASE):
                raise ValueError(
                    f"Potentially unsafe value in parameter '{key}': {value}"
                )


def run_quality_check(
    project: str,
    dataset: str,
    table: str,
    rule: Rule,
) -> QualityCheckResult:
    """Execute a single quality check rule.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        rule: Rule to execute

    Returns:
        QualityCheckResult with pass/fail status
    """
    if not rule.sql_template:
        return QualityCheckResult(
            rule_id=rule.id,
            passed=False,
            metric_value=None,
            threshold=None,
            violation_count=0,
            sample_violations=[],
            error="No SQL template defined for rule",
        )

    # Validate inputs to prevent SQL injection
    try:
        _validate_project_id(project)
        _validate_identifier(dataset, "dataset")
        _validate_identifier(table, "table")
        _validate_rule_parameters(rule.parameters)
    except ValueError as e:
        logger.error(f"Validation failed for rule {rule.id}: {e}")
        return QualityCheckResult(
            rule_id=rule.id,
            passed=False,
            metric_value=None,
            threshold=None,
            violation_count=0,
            sample_violations=[],
            error=f"Input validation failed: {e}",
        )

    client = bigquery.Client(project=project)

    # Substitute parameters in SQL template
    # Note: Parameters are validated above to prevent injection
    sql = rule.sql_template.format(
        project=project,
        dataset=dataset,
        table=table,
        **rule.parameters,
    )

    logger.debug(f"Executing rule {rule.id}: {sql[:200]}...")
    
    try:
        results = list(client.query(sql).result())
        
        if not results:
            return QualityCheckResult(
                rule_id=rule.id,
                passed=True,
                metric_value=None,
                threshold=rule.threshold,
                violation_count=0,
                sample_violations=[],
            )
        
        # For metric-based rules (returns a single value)
        if len(results) == 1 and len(results[0]) == 1:
            metric_value = float(list(dict(results[0]).values())[0])
            
            # Check against threshold
            if rule.threshold is not None:
                if rule.threshold_operator == ">=":
                    passed = metric_value >= rule.threshold
                elif rule.threshold_operator == "<=":
                    passed = metric_value <= rule.threshold
                elif rule.threshold_operator == "==":
                    passed = metric_value == rule.threshold
                else:
                    passed = metric_value >= rule.threshold
            else:
                passed = True
            
            return QualityCheckResult(
                rule_id=rule.id,
                passed=passed,
                metric_value=metric_value,
                threshold=rule.threshold,
                violation_count=0 if passed else 1,
                sample_violations=[],
            )
        
        # For row-returning rules (violations)
        violations = [dict(row) for row in results[:MAX_SAMPLE_VIOLATIONS]]
        
        return QualityCheckResult(
            rule_id=rule.id,
            passed=len(results) == 0,
            metric_value=None,
            threshold=None,
            violation_count=len(results),
            sample_violations=violations,
        )
        
    except Exception as e:
        return QualityCheckResult(
            rule_id=rule.id,
            passed=False,
            metric_value=None,
            threshold=None,
            violation_count=0,
            sample_violations=[],
            error=str(e),
        )


def check_null_percentage(
    project: str,
    dataset: str,
    table: str,
    column: str,
    max_null_pct: float = 5.0,
) -> QualityCheckResult:
    """Check null percentage for a column.
    
    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        column: Column to check
        max_null_pct: Maximum allowed null percentage
        
    Returns:
        QualityCheckResult
    """
    client = bigquery.Client(project=project)
    
    sql = f"""
    SELECT 
        ROUND(COUNTIF({column} IS NULL) * 100.0 / COUNT(*), 2) as null_pct
    FROM `{project}.{dataset}.{table}`
    """
    
    results = list(client.query(sql).result())
    null_pct = float(results[0]["null_pct"]) if results else 0.0
    
    return QualityCheckResult(
        rule_id=f"SLV-CMP-NULL-{column}",
        passed=null_pct <= max_null_pct,
        metric_value=null_pct,
        threshold=max_null_pct,
        violation_count=0 if null_pct <= max_null_pct else 1,
        sample_violations=[],
    )


def check_uniqueness(
    project: str,
    dataset: str,
    table: str,
    columns: list[str],
) -> QualityCheckResult:
    """Check uniqueness of column(s).
    
    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        columns: Columns that should be unique together
        
    Returns:
        QualityCheckResult
    """
    client = bigquery.Client(project=project)
    
    column_list = ", ".join(columns)
    
    sql = f"""
    SELECT {column_list}, COUNT(*) as dup_count
    FROM `{project}.{dataset}.{table}`
    GROUP BY {column_list}
    HAVING COUNT(*) > 1
    LIMIT 10
    """
    
    results = list(client.query(sql).result())
    duplicates = [dict(row) for row in results]
    
    return QualityCheckResult(
        rule_id=f"SLV-UNQ-{'-'.join(columns)}",
        passed=len(duplicates) == 0,
        metric_value=None,
        threshold=None,
        violation_count=sum(d["dup_count"] for d in duplicates) if duplicates else 0,
        sample_violations=duplicates,
    )


def create_violation_from_result(
    result: QualityCheckResult,
    table: str,
    rule: Rule,
) -> Violation | None:
    """Create a Violation from QualityCheckResult if failed.
    
    Args:
        result: Quality check result
        table: Table name
        rule: Rule that was checked
        
    Returns:
        Violation if failed, None if passed
    """
    if result.passed:
        return None
    
    message = f"Rule {rule.name} failed"
    if result.metric_value is not None and result.threshold is not None:
        message = f"{rule.name}: {result.metric_value:.2f} does not meet threshold {rule.threshold_operator} {result.threshold}"
    elif result.violation_count > 0:
        message = f"{rule.name}: {result.violation_count} violations found"
    
    return Violation(
        rule_id=rule.id,
        rule_name=rule.name,
        severity=rule.severity.value if hasattr(rule.severity, 'value') else str(rule.severity),
        table=table,
        message=message,
        expected=result.threshold,
        actual=result.metric_value or result.violation_count,
        row_count=result.violation_count,
        sample_values=result.sample_violations[:5],
    )
