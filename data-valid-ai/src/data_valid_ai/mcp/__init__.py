"""MCP (Model Context Protocol) integration module.

This module provides MCP Toolbox clients for BigQuery and other services.
The framework uses a hybrid approach:
- MCP Toolbox for standard queries (schema, partitions, validation rules)
- Direct SDK for operations not supported by MCP (dry-run for cost estimation)
"""

from data_valid_ai.mcp.bigquery_mcp import (
    BigQueryMCPClient,
    MCPConfig,
    get_bigquery_mcp_client,
)

__all__ = [
    "BigQueryMCPClient",
    "MCPConfig",
    "get_bigquery_mcp_client",
]
