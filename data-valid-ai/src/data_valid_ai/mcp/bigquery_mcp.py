"""BigQuery MCP Client - Wrapper for MCP Toolbox interactions.

This module provides a client for interacting with BigQuery through the
MCP Toolbox for Databases. It handles both MCP-based operations and
falls back to direct SDK calls when MCP is not available or for
operations not supported by MCP (like dry-run).

Usage:
    client = BigQueryMCPClient(project="my-project")

    # Uses MCP if available, falls back to direct SDK
    schema = client.get_table_schema(dataset="my_dataset", table="my_table")

    # Always uses direct SDK (dry-run not supported by MCP)
    cost = client.estimate_query_cost(query="SELECT * FROM table")
"""

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.cloud import bigquery

logger = logging.getLogger(__name__)


@dataclass
class MCPConfig:
    """Configuration for MCP Toolbox connection."""

    toolbox_path: str | None = None
    tools_file: Path | None = None
    use_mcp: bool = True

    @classmethod
    def from_env(cls) -> "MCPConfig":
        """Create config from environment variables."""
        toolbox_path = os.environ.get("MCP_TOOLBOX_PATH")
        tools_file_str = os.environ.get("MCP_TOOLS_FILE")
        use_mcp = os.environ.get("USE_MCP", "true").lower() == "true"

        tools_file = None
        if tools_file_str:
            tools_file = Path(tools_file_str)
        else:
            # Default to tools.yaml in this directory
            default_path = Path(__file__).parent / "tools.yaml"
            if default_path.exists():
                tools_file = default_path

        return cls(
            toolbox_path=toolbox_path,
            tools_file=tools_file,
            use_mcp=use_mcp and toolbox_path is not None,
        )


class BigQueryMCPClient:
    """Client for BigQuery operations via MCP Toolbox with SDK fallback.

    This client provides a unified interface for BigQuery operations.
    When MCP Toolbox is configured, it uses MCP for standard queries.
    For operations not supported by MCP (like dry-run), it uses direct SDK.

    Attributes:
        project: GCP project ID
        config: MCP configuration
        bq_client: Direct BigQuery client for fallback/dry-run
    """

    def __init__(
        self,
        project: str,
        location: str = "us-central1",
        config: MCPConfig | None = None,
    ) -> None:
        """Initialize the BigQuery MCP client.

        Args:
            project: GCP project ID
            location: GCP region
            config: Optional MCP configuration (auto-detected if not provided)
        """
        self.project = project
        self.location = location
        self.config = config or MCPConfig.from_env()

        # Always create a direct BigQuery client for fallback and dry-run
        self._bq_client: bigquery.Client | None = None

        if self.config.use_mcp:
            logger.info(f"MCP Toolbox enabled at {self.config.toolbox_path}")
        else:
            logger.info("MCP Toolbox not configured, using direct BigQuery SDK")

    @property
    def bq_client(self) -> bigquery.Client:
        """Lazy-load BigQuery client."""
        if self._bq_client is None:
            self._bq_client = bigquery.Client(project=self.project)
        return self._bq_client

    def get_table_schema(
        self,
        dataset: str,
        table: str,
    ) -> list[dict[str, Any]]:
        """Get table schema (columns, types, modes).

        Uses MCP if available, falls back to direct SDK.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            List of column definitions
        """
        if self.config.use_mcp:
            return self._mcp_get_table_schema(dataset, table)
        return self._sdk_get_table_schema(dataset, table)

    def get_table_constraints(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get primary key and foreign key constraints.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            Dict with primary_key_columns and foreign_keys
        """
        if self.config.use_mcp:
            return self._mcp_get_table_constraints(dataset, table)
        return self._sdk_get_table_constraints(dataset, table)

    def get_partition_info(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get partition configuration and statistics.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            Partition configuration and stats
        """
        if self.config.use_mcp:
            return self._mcp_get_partition_info(dataset, table)
        return self._sdk_get_partition_info(dataset, table)

    def execute_validation_query(
        self,
        query: str,
        max_results: int = 100,
    ) -> list[dict[str, Any]]:
        """Execute a validation SQL query.

        Args:
            query: SQL query to execute
            max_results: Maximum rows to return

        Returns:
            Query results as list of dicts
        """
        if self.config.use_mcp:
            return self._mcp_execute_query(query, max_results)
        return self._sdk_execute_query(query, max_results)

    def estimate_query_cost(
        self,
        query: str,
    ) -> dict[str, Any]:
        """Estimate query cost using dry-run.

        NOTE: Always uses direct SDK - MCP doesn't support dry-run.

        Args:
            query: SQL query to estimate

        Returns:
            Cost estimation with bytes processed
        """
        # Dry-run is NOT supported by MCP, always use direct SDK
        return self._sdk_estimate_cost(query)

    def get_table_storage_info(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get table storage statistics.

        Args:
            dataset: BigQuery dataset
            table: Table name

        Returns:
            Storage info including row count and bytes
        """
        if self.config.use_mcp:
            return self._mcp_get_table_storage(dataset, table)
        return self._sdk_get_table_storage(dataset, table)

    # -------------------------------------------------------------------------
    # MCP Implementation Methods
    # -------------------------------------------------------------------------

    def _mcp_get_table_schema(
        self,
        dataset: str,
        table: str,
    ) -> list[dict[str, Any]]:
        """Get schema via MCP Toolbox."""
        result = self._call_mcp_tool(
            "get-table-schema",
            project=self.project,
            dataset=dataset,
            table_name=table,
        )
        return result if result else self._sdk_get_table_schema(dataset, table)

    def _mcp_get_table_constraints(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get constraints via MCP Toolbox."""
        result = self._call_mcp_tool(
            "get-table-constraints",
            project=self.project,
            dataset=dataset,
            table_name=table,
        )

        if not result:
            return self._sdk_get_table_constraints(dataset, table)

        # Parse into structured format
        primary_key_columns = []
        foreign_keys = []

        for row in result:
            if row.get("constraint_type") == "PRIMARY KEY":
                primary_key_columns.append(row["column_name"])
            elif row.get("constraint_type") == "FOREIGN KEY":
                foreign_keys.append({
                    "constraint_name": row["constraint_name"],
                    "column": row["column_name"],
                })

        return {
            "primary_key_columns": primary_key_columns,
            "foreign_keys": foreign_keys,
        }

    def _mcp_get_partition_info(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get partition info via MCP Toolbox."""
        config_result = self._call_mcp_tool(
            "get-partition-config",
            project=self.project,
            dataset=dataset,
            table_name=table,
        )

        stats_result = self._call_mcp_tool(
            "get-partition-stats",
            project=self.project,
            dataset=dataset,
            table_name=table,
        )

        if not config_result:
            return self._sdk_get_partition_info(dataset, table)

        return {
            "is_partitioned": len(config_result) > 0,
            "partition_column": config_result[0]["column_name"] if config_result else None,
            "partition_type": config_result[0]["data_type"] if config_result else None,
            "partitions": stats_result or [],
        }

    def _mcp_execute_query(
        self,
        query: str,
        max_results: int,
    ) -> list[dict[str, Any]]:
        """Execute query via MCP Toolbox."""
        result = self._call_mcp_tool(
            "execute-validation-query",
            validation_sql=query,
        )

        if result is None:
            return self._sdk_execute_query(query, max_results)

        return result[:max_results]

    def _mcp_get_table_storage(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get storage info via MCP Toolbox."""
        result = self._call_mcp_tool(
            "get-table-storage",
            project=self.project,
            dataset=dataset,
            table_name=table,
        )

        if not result:
            return self._sdk_get_table_storage(dataset, table)

        return result[0] if result else {}

    def _call_mcp_tool(
        self,
        tool_name: str,
        **parameters: Any,
    ) -> list[dict[str, Any]] | None:
        """Call an MCP tool and return results.

        Args:
            tool_name: Name of the tool to call
            **parameters: Tool parameters

        Returns:
            List of result rows, or None if call failed
        """
        if not self.config.toolbox_path:
            logger.warning(f"MCP Toolbox not configured, cannot call {tool_name}")
            return None

        try:
            # Build MCP tool call command
            # Note: In production, this would use the MCP client SDK
            # For now, we fall back to SDK to avoid adding MCP dependency
            logger.debug(f"MCP tool call: {tool_name} with {parameters}")

            # TODO: Implement actual MCP client call when MCP SDK is added
            # For now, fall back to SDK
            logger.info(f"MCP call {tool_name} - falling back to SDK (MCP SDK not installed)")
            return None

        except Exception as e:
            logger.warning(f"MCP tool call failed for {tool_name}: {e}")
            return None

    # -------------------------------------------------------------------------
    # Direct SDK Implementation Methods (Fallback)
    # -------------------------------------------------------------------------

    def _sdk_get_table_schema(
        self,
        dataset: str,
        table: str,
    ) -> list[dict[str, Any]]:
        """Get schema via direct BigQuery SDK."""
        query = f"""
        SELECT
            column_name,
            data_type,
            is_nullable,
            is_partitioning_column,
            clustering_ordinal_position,
            description
        FROM `{self.project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
        WHERE table_name = '{table}'
        ORDER BY ordinal_position
        """
        results = list(self.bq_client.query(query).result())
        return [dict(row) for row in results]

    def _sdk_get_table_constraints(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get constraints via direct BigQuery SDK."""
        pk_query = f"""
        SELECT kcu.column_name
        FROM `{self.project}.{dataset}.INFORMATION_SCHEMA.TABLE_CONSTRAINTS` tc
        JOIN `{self.project}.{dataset}.INFORMATION_SCHEMA.KEY_COLUMN_USAGE` kcu
          ON tc.constraint_name = kcu.constraint_name
        WHERE tc.table_name = '{table}'
          AND tc.constraint_type = 'PRIMARY KEY'
        ORDER BY kcu.ordinal_position
        """

        fk_query = f"""
        SELECT
          tc.constraint_name,
          kcu.column_name AS fk_column,
          ccu.table_name AS referenced_table,
          ccu.column_name AS referenced_column
        FROM `{self.project}.{dataset}.INFORMATION_SCHEMA.TABLE_CONSTRAINTS` tc
        JOIN `{self.project}.{dataset}.INFORMATION_SCHEMA.KEY_COLUMN_USAGE` kcu
          ON tc.constraint_name = kcu.constraint_name
        JOIN `{self.project}.{dataset}.INFORMATION_SCHEMA.CONSTRAINT_COLUMN_USAGE` ccu
          ON tc.constraint_name = ccu.constraint_name
        WHERE tc.table_name = '{table}'
          AND tc.constraint_type = 'FOREIGN KEY'
        """

        try:
            pk_results = list(self.bq_client.query(pk_query).result())
            primary_key_columns = [row["column_name"] for row in pk_results]
        except Exception as e:
            logger.warning(f"Failed to get primary key constraints: {e}")
            primary_key_columns = []

        try:
            fk_results = list(self.bq_client.query(fk_query).result())
            foreign_keys = [
                {
                    "constraint_name": row["constraint_name"],
                    "column": row["fk_column"],
                    "referenced_table": row["referenced_table"],
                    "referenced_column": row["referenced_column"],
                }
                for row in fk_results
            ]
        except Exception as e:
            logger.warning(f"Failed to get foreign key constraints: {e}")
            foreign_keys = []

        return {
            "primary_key_columns": primary_key_columns,
            "foreign_keys": foreign_keys,
        }

    def _sdk_get_partition_info(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get partition info via direct BigQuery SDK."""
        config_query = f"""
        SELECT
            column_name,
            data_type,
            is_partitioning_column
        FROM `{self.project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
        WHERE table_name = '{table}'
          AND is_partitioning_column = 'YES'
        """

        stats_query = f"""
        SELECT
            partition_id,
            total_rows,
            total_logical_bytes,
            total_billable_bytes,
            last_modified_time,
            storage_tier
        FROM `{self.project}.{dataset}.INFORMATION_SCHEMA.PARTITIONS`
        WHERE table_name = '{table}'
          AND partition_id != '__NULL__'
        ORDER BY partition_id
        """

        config_results = list(self.bq_client.query(config_query).result())
        stats_results = list(self.bq_client.query(stats_query).result())

        return {
            "is_partitioned": len(config_results) > 0,
            "partition_column": config_results[0]["column_name"] if config_results else None,
            "partition_type": config_results[0]["data_type"] if config_results else None,
            "partitions": [dict(row) for row in stats_results],
        }

    def _sdk_execute_query(
        self,
        query: str,
        max_results: int,
    ) -> list[dict[str, Any]]:
        """Execute query via direct BigQuery SDK."""
        results = list(self.bq_client.query(query).result())
        return [dict(row) for row in results[:max_results]]

    def _sdk_estimate_cost(
        self,
        query: str,
    ) -> dict[str, Any]:
        """Estimate cost via direct BigQuery SDK dry-run."""
        job_config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)

        try:
            query_job = self.bq_client.query(query, job_config=job_config)
            bytes_processed = query_job.total_bytes_processed or 0

            # BigQuery pricing: $5 per TB
            cost_per_byte = 5.0 / (1024 ** 4)  # $5 per TB
            estimated_cost = bytes_processed * cost_per_byte

            return {
                "bytes_processed": bytes_processed,
                "bytes_processed_gb": bytes_processed / (1024 ** 3),
                "estimated_cost_usd": estimated_cost,
                "referenced_tables": [
                    f"{t.project}.{t.dataset_id}.{t.table_id}"
                    for t in (query_job.referenced_tables or [])
                ],
            }
        except Exception as e:
            logger.error(f"Dry-run failed: {e}")
            return {
                "bytes_processed": 0,
                "bytes_processed_gb": 0,
                "estimated_cost_usd": 0,
                "error": str(e),
            }

    def _sdk_get_table_storage(
        self,
        dataset: str,
        table: str,
    ) -> dict[str, Any]:
        """Get storage info via direct BigQuery SDK."""
        query = f"""
        SELECT
            total_rows,
            total_logical_bytes,
            total_billable_bytes,
            active_logical_bytes,
            long_term_logical_bytes
        FROM `{self.project}.{dataset}.INFORMATION_SCHEMA.TABLE_STORAGE`
        WHERE table_name = '{table}'
        """

        results = list(self.bq_client.query(query).result())
        return dict(results[0]) if results else {}


# Singleton instance
_client: BigQueryMCPClient | None = None


def get_bigquery_mcp_client(
    project: str | None = None,
    location: str = "us-central1",
) -> BigQueryMCPClient:
    """Get or create BigQueryMCPClient singleton.

    Args:
        project: GCP project (uses env if not provided)
        location: GCP region

    Returns:
        BigQueryMCPClient instance
    """
    global _client

    if _client is None:
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        if not proj:
            raise ValueError("Project required. Set GOOGLE_CLOUD_PROJECT or pass project=")
        _client = BigQueryMCPClient(project=proj, location=location)

    return _client
