"""BigQuery client for fetching validation results."""

from typing import Any

from google.cloud import bigquery


class ValidationResultsClient:
    """Client for querying validation results from BigQuery."""

    def __init__(
        self,
        project: str,
        dataset: str,
        table: str = "validation_results",
    ):
        """Initialize the BigQuery client.

        Args:
            project: GCP project ID
            dataset: BigQuery dataset name
            table: Validation results table name
        """
        self.project = project
        self.dataset = dataset
        self.table = table
        self.table_id = f"{project}.{dataset}.{table}"
        self.client = bigquery.Client(project=project)

    def list_tables(self) -> list[str]:
        """Get all unique validated table names.

        Returns:
            List of fully qualified table names that have been validated
        """
        query = f"""
            SELECT DISTINCT `table`
            FROM `{self.table_id}`
            ORDER BY `table`
        """
        results = self.client.query(query).result()
        return [row["table"] for row in results]

    def get_latest_result(self, table_name: str) -> dict[str, Any] | None:
        """Get the latest validation result for a specific table.

        Args:
            table_name: Fully qualified table name to get results for

        Returns:
            Latest validation result as a dictionary, or None if not found
        """
        query = f"""
            SELECT *
            FROM `{self.table_id}`
            WHERE `table` = @table_name
            ORDER BY started_at DESC
            LIMIT 1
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("table_name", "STRING", table_name)
            ]
        )
        results = self.client.query(query, job_config=job_config).result()
        
        for row in results:
            return dict(row)
        return None

    def list_results(self, limit: int = 50) -> list[dict[str, Any]]:
        """Get recent validation results.

        Args:
            limit: Maximum number of results to return

        Returns:
            List of validation results as dictionaries
        """
        query = f"""
            SELECT *
            FROM `{self.table_id}`
            ORDER BY started_at DESC
            LIMIT @limit
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("limit", "INT64", limit)
            ]
        )
        results = self.client.query(query, job_config=job_config).result()
        return [dict(row) for row in results]

    def get_results_by_status(
        self, status: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Get validation results filtered by status.

        Args:
            status: Status to filter by (passed, failed, warning, error)
            limit: Maximum number of results to return

        Returns:
            List of validation results as dictionaries
        """
        query = f"""
            SELECT *
            FROM `{self.table_id}`
            WHERE status = @status
            ORDER BY started_at DESC
            LIMIT @limit
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("status", "STRING", status),
                bigquery.ScalarQueryParameter("limit", "INT64", limit),
            ]
        )
        results = self.client.query(query, job_config=job_config).result()
        return [dict(row) for row in results]

    def get_summary_stats(self) -> dict[str, Any]:
        """Get summary statistics across all validations.

        Returns:
            Dictionary with summary statistics
        """
        query = f"""
            SELECT
                COUNT(*) as total_runs,
                COUNT(DISTINCT `table`) as total_tables,
                COUNTIF(status = 'passed') as passed_count,
                COUNTIF(status = 'failed') as failed_count,
                COUNTIF(status = 'warning') as warning_count,
                AVG(pass_rate) as avg_pass_rate,
                MAX(started_at) as last_run
            FROM `{self.table_id}`
        """
        results = self.client.query(query).result()
        
        for row in results:
            return dict(row)
        return {}
