"""Reconciliation tool for cross-layer and source validation.

Compares row counts and aggregates between tables to ensure
data consistency across the medallion architecture.
"""

from dataclasses import dataclass
from typing import Any

from google.cloud import bigquery


@dataclass
class ReconciliationResult:
    """Result of a reconciliation check."""
    
    source_table: str
    target_table: str
    is_reconciled: bool
    source_count: int
    target_count: int
    count_difference: int
    count_difference_pct: float
    aggregate_checks: list[dict[str, Any]]
    issues: list[str]


def reconcile_tables(
    project: str,
    source_dataset: str,
    source_table: str,
    target_dataset: str,
    target_table: str,
    tolerance_pct: float = 0.0,
    aggregate_columns: list[str] | None = None,
) -> ReconciliationResult:
    """Reconcile row counts and aggregates between two tables.
    
    Args:
        project: GCP project ID
        source_dataset: Source table dataset
        source_table: Source table name
        target_dataset: Target table dataset
        target_table: Target table name
        tolerance_pct: Allowed percentage difference
        aggregate_columns: Columns to compare aggregates for
        
    Returns:
        ReconciliationResult with comparison details
    """
    client = bigquery.Client(project=project)
    
    source_fqn = f"{project}.{source_dataset}.{source_table}"
    target_fqn = f"{project}.{target_dataset}.{target_table}"
    
    # Get row counts
    source_count = _get_row_count(client, source_fqn)
    target_count = _get_row_count(client, target_fqn)
    
    count_diff = abs(source_count - target_count)
    count_diff_pct = (count_diff / source_count * 100) if source_count > 0 else 0.0
    
    issues = []
    
    # Check row count tolerance
    if count_diff_pct > tolerance_pct:
        issues.append(
            f"Row count difference {count_diff_pct:.2f}% exceeds tolerance {tolerance_pct}%"
        )
    
    # Compare aggregates if requested
    aggregate_results = []
    if aggregate_columns:
        for col in aggregate_columns:
            agg_result = _compare_aggregate(client, source_fqn, target_fqn, col)
            aggregate_results.append(agg_result)
            
            if not agg_result["is_match"]:
                issues.append(
                    f"Aggregate mismatch for {col}: source={agg_result['source_value']}, "
                    f"target={agg_result['target_value']}"
                )
    
    return ReconciliationResult(
        source_table=source_fqn,
        target_table=target_fqn,
        is_reconciled=len(issues) == 0,
        source_count=source_count,
        target_count=target_count,
        count_difference=count_diff,
        count_difference_pct=round(count_diff_pct, 4),
        aggregate_checks=aggregate_results,
        issues=issues,
    )


def _get_row_count(client: bigquery.Client, table_fqn: str) -> int:
    """Get row count for a table."""
    sql = f"SELECT COUNT(*) as cnt FROM `{table_fqn}`"
    results = list(client.query(sql).result())
    return results[0]["cnt"] if results else 0


def _compare_aggregate(
    client: bigquery.Client,
    source_fqn: str,
    target_fqn: str,
    column: str,
) -> dict[str, Any]:
    """Compare SUM of a column between two tables."""
    sql = f"""
    SELECT 
        (SELECT SUM({column}) FROM `{source_fqn}`) as source_sum,
        (SELECT SUM({column}) FROM `{target_fqn}`) as target_sum
    """
    
    results = list(client.query(sql).result())
    
    if not results:
        return {
            "column": column,
            "source_value": None,
            "target_value": None,
            "is_match": False,
            "difference": None,
        }
    
    source_val = results[0]["source_sum"]
    target_val = results[0]["target_sum"]
    
    # Handle None values
    if source_val is None and target_val is None:
        return {
            "column": column,
            "source_value": None,
            "target_value": None,
            "is_match": True,
            "difference": 0,
        }
    
    if source_val is None or target_val is None:
        return {
            "column": column,
            "source_value": source_val,
            "target_value": target_val,
            "is_match": False,
            "difference": None,
        }
    
    difference = abs(source_val - target_val)
    
    return {
        "column": column,
        "source_value": float(source_val),
        "target_value": float(target_val),
        "is_match": difference == 0,
        "difference": float(difference),
    }


def check_bronze_to_silver(
    project: str,
    bronze_dataset: str,
    bronze_table: str,
    silver_dataset: str,
    silver_table: str,
) -> ReconciliationResult:
    """Check Bronze to Silver layer reconciliation.
    
    Bronze should have >= Silver rows (some may be filtered/deduplicated).
    """
    result = reconcile_tables(
        project=project,
        source_dataset=bronze_dataset,
        source_table=bronze_table,
        target_dataset=silver_dataset,
        target_table=silver_table,
        tolerance_pct=100.0,  # Silver can have fewer rows
    )
    
    # Additional Bronze-specific check
    if result.target_count > result.source_count:
        result.issues.append(
            f"Silver has MORE rows than Bronze ({result.target_count} > {result.source_count})"
        )
        result.is_reconciled = False
    
    return result


def check_silver_to_gold(
    project: str,
    silver_dataset: str,
    silver_table: str,
    gold_dataset: str,
    gold_table: str,
    aggregate_columns: list[str] | None = None,
) -> ReconciliationResult:
    """Check Silver to Gold layer reconciliation.
    
    Gold is typically aggregated, so row counts won't match.
    Use aggregate columns for comparison.
    """
    return reconcile_tables(
        project=project,
        source_dataset=silver_dataset,
        source_table=silver_table,
        target_dataset=gold_dataset,
        target_table=gold_table,
        tolerance_pct=100.0,  # Row counts expected to differ
        aggregate_columns=aggregate_columns,
    )
