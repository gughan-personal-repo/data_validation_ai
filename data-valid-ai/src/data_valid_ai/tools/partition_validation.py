"""Partition validation tool for BigQuery tables.

This tool validates partition configuration, checks for hot partitions,
and verifies that queries utilize partition pruning effectively.
"""

import logging
from dataclasses import dataclass
from typing import Any

from google.cloud import bigquery

from data_valid_ai.constants import (
    HOT_PARTITION_MULTIPLIER,
    PARTITION_COUNT_WARNING,
    VALID_PARTITION_TYPES,
)

logger = logging.getLogger(__name__)


@dataclass
class PartitionStats:
    """Statistics about table partitions."""
    
    is_partitioned: bool
    partition_column: str | None
    partition_type: str | None
    partition_count: int
    total_rows: int
    total_bytes_gb: float
    average_partition_bytes_gb: float
    hot_partitions: list[dict[str, Any]]
    empty_partitions: list[str]
    is_valid: bool
    issues: list[str]


def get_partition_config(project: str, dataset: str, table: str) -> dict[str, Any]:
    """Get partition configuration from INFORMATION_SCHEMA.
    
    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        
    Returns:
        Partition configuration details
    """
    client = bigquery.Client(project=project)
    
    query = f"""
    SELECT 
        column_name,
        data_type,
        is_partitioning_column
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}'
      AND is_partitioning_column = 'YES'
    """
    
    results = list(client.query(query).result())
    
    if not results:
        return {
            "is_partitioned": False,
            "partition_column": None,
            "partition_type": None,
        }
    
    partition_col = dict(results[0])
    return {
        "is_partitioned": True,
        "partition_column": partition_col["column_name"],
        "partition_type": partition_col["data_type"],
    }


def get_partition_stats(project: str, dataset: str, table: str) -> PartitionStats:
    """Get comprehensive partition statistics.
    
    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        
    Returns:
        PartitionStats with detailed partition information
    """
    client = bigquery.Client(project=project)
    
    # Get partition config first
    config = get_partition_config(project, dataset, table)
    
    if not config["is_partitioned"]:
        return PartitionStats(
            is_partitioned=False,
            partition_column=None,
            partition_type=None,
            partition_count=0,
            total_rows=0,
            total_bytes_gb=0.0,
            average_partition_bytes_gb=0.0,
            hot_partitions=[],
            empty_partitions=[],
            is_valid=False,
            issues=["Table is not partitioned"],
        )
    
    # Get partition statistics
    query = f"""
    SELECT 
        partition_id,
        total_rows,
        total_logical_bytes,
        total_billable_bytes,
        last_modified_time,
        storage_tier
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.PARTITIONS`
    WHERE table_name = '{table}'
      AND partition_id != '__NULL__'
    ORDER BY partition_id
    """
    
    results = list(client.query(query).result())
    partitions = [dict(row) for row in results]
    
    if not partitions:
        return PartitionStats(
            is_partitioned=True,
            partition_column=config["partition_column"],
            partition_type=config["partition_type"],
            partition_count=0,
            total_rows=0,
            total_bytes_gb=0.0,
            average_partition_bytes_gb=0.0,
            hot_partitions=[],
            empty_partitions=[],
            is_valid=True,
            issues=[],
        )
    
    # Calculate statistics
    total_rows = sum(p["total_rows"] or 0 for p in partitions)
    total_bytes = sum(p["total_logical_bytes"] or 0 for p in partitions)
    avg_bytes = total_bytes / len(partitions) if partitions else 0
    
    # Detect hot partitions (>Nx average, where N is configurable)
    hot_threshold = avg_bytes * HOT_PARTITION_MULTIPLIER
    hot_partitions = [
        {
            "partition_id": p["partition_id"],
            "rows": p["total_rows"],
            "bytes_gb": (p["total_logical_bytes"] or 0) / (1024**3),
            "multiplier": (p["total_logical_bytes"] or 0) / avg_bytes if avg_bytes > 0 else 0,
        }
        for p in partitions
        if (p["total_logical_bytes"] or 0) > hot_threshold
    ]
    
    # Detect empty partitions
    empty_partitions = [
        p["partition_id"] for p in partitions
        if (p["total_rows"] or 0) == 0
    ]
    
    # Identify issues
    issues = []
    if hot_partitions:
        issues.append(f"{len(hot_partitions)} hot partition(s) detected (>{HOT_PARTITION_MULTIPLIER}x average size)")
    if empty_partitions:
        issues.append(f"{len(empty_partitions)} empty partition(s) found")
    if len(partitions) > PARTITION_COUNT_WARNING:
        issues.append(f"Partition count ({len(partitions)}) approaching limit ({PARTITION_COUNT_WARNING})")
    
    return PartitionStats(
        is_partitioned=True,
        partition_column=config["partition_column"],
        partition_type=config["partition_type"],
        partition_count=len(partitions),
        total_rows=total_rows,
        total_bytes_gb=round(total_bytes / (1024**3), 4),
        average_partition_bytes_gb=round(avg_bytes / (1024**3), 6),
        hot_partitions=hot_partitions,
        empty_partitions=empty_partitions,
        is_valid=len(issues) == 0,
        issues=issues,
    )


def validate_partition_key(project: str, dataset: str, table: str) -> dict[str, Any]:
    """Validate that partition key is appropriate.
    
    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        
    Returns:
        Validation result with recommendations
    """
    config = get_partition_config(project, dataset, table)
    
    if not config["is_partitioned"]:
        return {
            "is_valid": False,
            "partition_column": None,
            "recommendation": "Table should be partitioned for cost optimization",
        }
    
    is_valid_type = config["partition_type"] in VALID_PARTITION_TYPES

    return {
        "is_valid": is_valid_type,
        "partition_column": config["partition_column"],
        "partition_type": config["partition_type"],
        "recommendation": None if is_valid_type else f"Consider using {VALID_PARTITION_TYPES} for partition column",
    }


def check_partition_pruning(query: str, partition_column: str) -> dict[str, Any]:
    """Check if query filters on partition column.
    
    Args:
        query: SQL query to analyze
        partition_column: Name of partition column
        
    Returns:
        Analysis result with recommendation
    """
    query_lower = query.lower()
    partition_col_lower = partition_column.lower()
    
    # Check if partition column is in WHERE clause
    has_where = "where" in query_lower
    has_partition_filter = partition_col_lower in query_lower and has_where
    
    # Check for common partition patterns
    patterns_found = []
    if f"{partition_col_lower} =" in query_lower:
        patterns_found.append("equality filter")
    if f"{partition_col_lower} >" in query_lower or f"{partition_col_lower} <" in query_lower:
        patterns_found.append("range filter")
    if f"{partition_col_lower} between" in query_lower:
        patterns_found.append("BETWEEN filter")
    if f"{partition_col_lower} in" in query_lower:
        patterns_found.append("IN filter")
    
    return {
        "has_partition_filter": has_partition_filter,
        "partition_column": partition_column,
        "filter_patterns": patterns_found,
        "pruning_effective": len(patterns_found) > 0,
        "recommendation": None if has_partition_filter else 
            f"Add WHERE {partition_column} = ... to enable partition pruning",
    }
