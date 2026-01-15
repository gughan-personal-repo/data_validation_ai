"""Cost estimation tool for BigQuery queries.

This tool implements left-shift validation by estimating query costs
BEFORE execution using BigQuery's dry run capability.
"""

from dataclasses import dataclass
from typing import Any

from google.cloud import bigquery


@dataclass
class CostEstimate:
    """Result of a cost estimation."""
    
    bytes_processed: int
    bytes_processed_gb: float
    estimated_cost_usd: float
    referenced_tables: list[str]
    schema_fields: list[str]
    within_budget: bool
    budget_usd: float
    recommendation: str  # APPROVE, WARN, REJECT


# BigQuery on-demand pricing (USD per TiB)
COST_PER_TIB_USD = 6.25


def execute_dry_run(query: str, project: str) -> dict[str, Any]:
    """Execute a dry run to estimate query cost.
    
    Args:
        query: SQL query to analyze
        project: GCP project ID
        
    Returns:
        Dictionary with bytes processed, cost estimate, and referenced tables
    """
    client = bigquery.Client(project=project)
    
    job_config = bigquery.QueryJobConfig(
        dry_run=True,
        use_query_cache=False
    )
    
    query_job = client.query(query, job_config=job_config)
    
    bytes_processed = query_job.total_bytes_processed
    bytes_gb = bytes_processed / (1024**3)
    
    # Calculate cost (on-demand pricing)
    cost_usd = (bytes_processed / (1024**4)) * COST_PER_TIB_USD
    
    return {
        "bytes_processed": bytes_processed,
        "bytes_processed_gb": round(bytes_gb, 4),
        "estimated_cost_usd": round(cost_usd, 6),
        "referenced_tables": [
            f"{t.project}.{t.dataset_id}.{t.table_id}"
            for t in (query_job.referenced_tables or [])
        ],
        "schema_fields": [
            f.name for f in (query_job.schema or [])
        ],
    }


def estimate_cost(
    query: str,
    project: str,
    budget_usd: float = 5.0,
    warn_threshold_pct: float = 80.0,
) -> CostEstimate:
    """Estimate query cost and check against budget.
    
    Args:
        query: SQL query to analyze
        project: GCP project ID
        budget_usd: Maximum allowed cost in USD
        warn_threshold_pct: Percentage of budget to trigger warning
        
    Returns:
        CostEstimate with recommendation
    """
    dry_run_result = execute_dry_run(query, project)
    
    estimated_cost = dry_run_result["estimated_cost_usd"]
    warn_threshold = budget_usd * (warn_threshold_pct / 100)
    
    if estimated_cost > budget_usd:
        recommendation = "REJECT"
    elif estimated_cost > warn_threshold:
        recommendation = "WARN"
    else:
        recommendation = "APPROVE"
    
    return CostEstimate(
        bytes_processed=dry_run_result["bytes_processed"],
        bytes_processed_gb=dry_run_result["bytes_processed_gb"],
        estimated_cost_usd=estimated_cost,
        referenced_tables=dry_run_result["referenced_tables"],
        schema_fields=dry_run_result["schema_fields"],
        within_budget=estimated_cost <= budget_usd,
        budget_usd=budget_usd,
        recommendation=recommendation,
    )


def check_query_efficiency(query: str) -> dict[str, Any]:
    """Analyze query for common inefficiencies.
    
    Args:
        query: SQL query to analyze
        
    Returns:
        Dictionary with efficiency issues and suggestions
    """
    issues = []
    suggestions = []
    
    query_upper = query.upper()
    
    # Check for SELECT *
    if "SELECT *" in query_upper or "SELECT\n*" in query_upper:
        issues.append("SELECT * detected - selecting all columns")
        suggestions.append("Select only required columns to reduce bytes scanned")
    
    # Check for missing WHERE clause
    if "WHERE" not in query_upper:
        issues.append("No WHERE clause - may scan entire table")
        suggestions.append("Add partition filter to enable partition pruning")
    
    # Check for CROSS JOIN
    if "CROSS JOIN" in query_upper:
        issues.append("CROSS JOIN detected - potentially expensive operation")
        suggestions.append("Consider using INNER JOIN with proper join conditions")
    
    # Check for ORDER BY without LIMIT
    if "ORDER BY" in query_upper and "LIMIT" not in query_upper:
        issues.append("ORDER BY without LIMIT - sorting entire result set")
        suggestions.append("Add LIMIT clause to reduce sorting overhead")
    
    return {
        "is_efficient": len(issues) == 0,
        "issues": issues,
        "suggestions": suggestions,
    }
