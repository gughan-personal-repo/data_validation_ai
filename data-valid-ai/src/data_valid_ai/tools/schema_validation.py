"""Schema validation tool for BigQuery tables.

Validates schema consistency and detects schema drift between
expected and actual table schemas.

Uses BigQueryMCPClient for MCP Toolbox integration when available,
falls back to direct SDK otherwise.
"""

import logging
from dataclasses import dataclass
from typing import Any

from google.cloud import bigquery

logger = logging.getLogger(__name__)


@dataclass
class SchemaField:
    """Representation of a BigQuery schema field."""
    
    name: str
    field_type: str
    mode: str  # NULLABLE, REQUIRED, REPEATED
    description: str | None = None


@dataclass
class SchemaDiff:
    """Result of schema comparison."""
    
    is_match: bool
    added_columns: list[str]
    removed_columns: list[str]
    type_changes: list[dict[str, Any]]
    mode_changes: list[dict[str, Any]]
    issues: list[str]


def get_table_schema(
    project: str,
    dataset: str,
    table: str,
    use_mcp: bool = True,
) -> list[SchemaField]:
    """Get schema from BigQuery table.

    Attempts to use MCP Toolbox if available, falls back to direct SDK.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        use_mcp: Whether to try MCP client first

    Returns:
        List of SchemaField objects
    """
    if use_mcp:
        try:
            from data_valid_ai.mcp import get_bigquery_mcp_client

            mcp_client = get_bigquery_mcp_client(project=project)
            schema_rows = mcp_client.get_table_schema(dataset=dataset, table=table)

            return [
                SchemaField(
                    name=row["column_name"],
                    field_type=row["data_type"],
                    mode="NULLABLE" if row.get("is_nullable") == "YES" else "REQUIRED",
                    description=row.get("description"),
                )
                for row in schema_rows
            ]
        except Exception as e:
            logger.debug(f"MCP schema fetch failed, falling back to SDK: {e}")

    # Fallback to direct SDK
    client = bigquery.Client(project=project)
    table_ref = client.get_table(f"{project}.{dataset}.{table}")

    return [
        SchemaField(
            name=field.name,
            field_type=field.field_type,
            mode=field.mode,
            description=field.description,
        )
        for field in table_ref.schema
    ]


def compare_schemas(
    expected: list[SchemaField],
    actual: list[SchemaField],
) -> SchemaDiff:
    """Compare two schemas and identify differences.
    
    Args:
        expected: Expected schema fields
        actual: Actual schema fields
        
    Returns:
        SchemaDiff with differences
    """
    expected_map = {f.name: f for f in expected}
    actual_map = {f.name: f for f in actual}
    
    expected_names = set(expected_map.keys())
    actual_names = set(actual_map.keys())
    
    # Find added and removed columns
    added = list(actual_names - expected_names)
    removed = list(expected_names - actual_names)
    
    # Find type and mode changes
    type_changes = []
    mode_changes = []
    
    for name in expected_names & actual_names:
        exp_field = expected_map[name]
        act_field = actual_map[name]
        
        if exp_field.field_type != act_field.field_type:
            type_changes.append({
                "column": name,
                "expected_type": exp_field.field_type,
                "actual_type": act_field.field_type,
            })
        
        if exp_field.mode != act_field.mode:
            mode_changes.append({
                "column": name,
                "expected_mode": exp_field.mode,
                "actual_mode": act_field.mode,
            })
    
    # Build issues list
    issues = []
    if added:
        issues.append(f"New columns added: {', '.join(added)}")
    if removed:
        issues.append(f"Columns removed: {', '.join(removed)}")
    for tc in type_changes:
        issues.append(f"Column {tc['column']} type changed: {tc['expected_type']} -> {tc['actual_type']}")
    for mc in mode_changes:
        issues.append(f"Column {mc['column']} mode changed: {mc['expected_mode']} -> {mc['actual_mode']}")
    
    is_match = len(issues) == 0
    
    return SchemaDiff(
        is_match=is_match,
        added_columns=added,
        removed_columns=removed,
        type_changes=type_changes,
        mode_changes=mode_changes,
        issues=issues,
    )


def validate_schema(
    project: str,
    dataset: str,
    table: str,
    expected_schema: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate table schema against expected schema.
    
    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        expected_schema: List of expected field definitions
        
    Returns:
        Validation result
    """
    # Get actual schema
    actual = get_table_schema(project, dataset, table)
    
    # Convert expected to SchemaField
    expected = [
        SchemaField(
            name=f["name"],
            field_type=f.get("type", "STRING"),
            mode=f.get("mode", "NULLABLE"),
            description=f.get("description"),
        )
        for f in expected_schema
    ]
    
    # Compare
    diff = compare_schemas(expected, actual)
    
    return {
        "is_valid": diff.is_match,
        "added_columns": diff.added_columns,
        "removed_columns": diff.removed_columns,
        "type_changes": diff.type_changes,
        "mode_changes": diff.mode_changes,
        "issues": diff.issues,
    }


@dataclass
class TableConstraints:
    """Primary key and foreign key constraints for a table."""

    primary_key_columns: list[str]
    foreign_keys: list[dict[str, Any]]

    @property
    def has_primary_key(self) -> bool:
        """Check if table has a primary key defined."""
        return len(self.primary_key_columns) > 0

    @property
    def is_composite_key(self) -> bool:
        """Check if primary key spans multiple columns."""
        return len(self.primary_key_columns) > 1


def get_table_constraints(
    project: str,
    dataset: str,
    table: str,
    use_mcp: bool = True,
) -> TableConstraints:
    """Get primary key and foreign key constraints for a table.

    Fetches constraint metadata from BigQuery INFORMATION_SCHEMA.
    Note: BigQuery constraints are declarative (not enforced).

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        use_mcp: Whether to try MCP client first

    Returns:
        TableConstraints with PK and FK information
    """
    if use_mcp:
        try:
            from data_valid_ai.mcp import get_bigquery_mcp_client

            client = get_bigquery_mcp_client(project=project)
            result = client.get_table_constraints(dataset=dataset, table=table)

            return TableConstraints(
                primary_key_columns=result.get("primary_key_columns", []),
                foreign_keys=result.get("foreign_keys", []),
            )
        except Exception as e:
            logger.debug(f"MCP constraint fetch failed, falling back to SDK: {e}")

    # Fallback to direct SDK
    client = bigquery.Client(project=project)

    # Get primary key columns
    pk_query = f"""
    SELECT kcu.column_name
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.TABLE_CONSTRAINTS` tc
    JOIN `{project}.{dataset}.INFORMATION_SCHEMA.KEY_COLUMN_USAGE` kcu
      ON tc.constraint_name = kcu.constraint_name
    WHERE tc.table_name = '{table}'
      AND tc.constraint_type = 'PRIMARY KEY'
    ORDER BY kcu.ordinal_position
    """

    try:
        pk_results = list(client.query(pk_query).result())
        primary_key_columns = [row["column_name"] for row in pk_results]
    except Exception as e:
        logger.warning(f"Failed to get primary key constraints: {e}")
        primary_key_columns = []

    # Get foreign key information
    fk_query = f"""
    SELECT
      tc.constraint_name,
      kcu.column_name AS fk_column,
      ccu.table_name AS referenced_table,
      ccu.column_name AS referenced_column
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.TABLE_CONSTRAINTS` tc
    JOIN `{project}.{dataset}.INFORMATION_SCHEMA.KEY_COLUMN_USAGE` kcu
      ON tc.constraint_name = kcu.constraint_name
    JOIN `{project}.{dataset}.INFORMATION_SCHEMA.CONSTRAINT_COLUMN_USAGE` ccu
      ON tc.constraint_name = ccu.constraint_name
    WHERE tc.table_name = '{table}'
      AND tc.constraint_type = 'FOREIGN KEY'
    """

    try:
        fk_results = list(client.query(fk_query).result())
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

    return TableConstraints(
        primary_key_columns=primary_key_columns,
        foreign_keys=foreign_keys,
    )


def generate_key_validation_rules(
    project: str,
    dataset: str,
    table: str,
    constraints: TableConstraints | None = None,
) -> list[dict[str, Any]]:
    """Generate validation rules based on detected key constraints.

    Creates uniqueness rules for primary keys and referential integrity
    rules for foreign keys based on the table's declared constraints.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        constraints: Pre-fetched constraints (fetches if not provided)

    Returns:
        List of dynamically generated rule definitions
    """
    if constraints is None:
        constraints = get_table_constraints(project, dataset, table)

    rules = []
    table_fqn = f"{project}.{dataset}.{table}"

    # Generate primary key uniqueness rule
    if constraints.has_primary_key:
        pk_cols = ", ".join(constraints.primary_key_columns)
        pk_col_list = constraints.primary_key_columns

        rules.append({
            "id": f"AUTO-PK-{table.upper()}",
            "name": f"Primary Key Uniqueness ({pk_cols})",
            "description": f"Auto-generated: Primary key columns must be unique",
            "category": "uniqueness",
            "severity": "critical",
            "sql_template": f"""
                SELECT {pk_cols}, COUNT(*) as duplicate_count
                FROM `{{project}}.{{dataset}}.{{table}}`
                GROUP BY {pk_cols}
                HAVING COUNT(*) > 1
                LIMIT 100
            """,
            "parameters": {},
            "auto_generated": True,
            "source_constraint": "PRIMARY KEY",
            "columns": pk_col_list,
        })

    # Generate foreign key referential integrity rules
    for fk in constraints.foreign_keys:
        fk_col = fk["column"]
        ref_table = fk["referenced_table"]
        ref_col = fk["referenced_column"]

        rules.append({
            "id": f"AUTO-FK-{table.upper()}-{fk_col.upper()}",
            "name": f"Foreign Key Integrity ({fk_col} -> {ref_table}.{ref_col})",
            "description": f"Auto-generated: {fk_col} must reference valid {ref_table}.{ref_col}",
            "category": "referential_integrity",
            "severity": "high",
            "sql_template": f"""
                SELECT t.{fk_col}, COUNT(*) as orphan_count
                FROM `{{project}}.{{dataset}}.{{table}}` t
                LEFT JOIN `{{project}}.{{dataset}}.{ref_table}` r
                  ON t.{fk_col} = r.{ref_col}
                WHERE t.{fk_col} IS NOT NULL
                  AND r.{ref_col} IS NULL
                GROUP BY t.{fk_col}
                LIMIT 100
            """,
            "parameters": {},
            "auto_generated": True,
            "source_constraint": fk["constraint_name"],
            "columns": [fk_col],
            "references": {
                "table": ref_table,
                "column": ref_col,
            },
        })

    return rules


def detect_schema_drift(
    project: str,
    dataset: str,
    table: str,
    reference_project: str | None = None,
    reference_dataset: str | None = None,
    reference_table: str | None = None,
) -> dict[str, Any]:
    """Detect schema drift between two tables.
    
    Args:
        project: GCP project ID for target table
        dataset: BigQuery dataset for target
        table: Target table name
        reference_project: GCP project for reference (defaults to target project)
        reference_dataset: Dataset for reference (defaults to target dataset)
        reference_table: Reference table name (defaults to target table)
        
    Returns:
        Schema drift analysis
    """
    # Use defaults for reference
    ref_project = reference_project or project
    ref_dataset = reference_dataset or dataset
    ref_table = reference_table or table
    
    # Get both schemas
    try:
        expected = get_table_schema(ref_project, ref_dataset, ref_table)
    except Exception as e:
        return {
            "has_drift": None,
            "error": f"Could not get reference schema: {e}",
        }
    
    actual = get_table_schema(project, dataset, table)
    
    # Compare
    diff = compare_schemas(expected, actual)
    
    return {
        "has_drift": not diff.is_match,
        "reference_table": f"{ref_project}.{ref_dataset}.{ref_table}",
        "target_table": f"{project}.{dataset}.{table}",
        "added_columns": diff.added_columns,
        "removed_columns": diff.removed_columns,
        "type_changes": diff.type_changes,
        "mode_changes": diff.mode_changes,
        "drift_summary": diff.issues,
    }
