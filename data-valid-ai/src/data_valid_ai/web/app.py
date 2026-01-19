"""FastAPI application for the validation results dashboard."""

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from data_valid_ai.web.bq_client import ValidationResultsClient


def create_app(
    project: str,
    dataset: str,
    table: str = "validation_results",
) -> FastAPI:
    """Create the FastAPI application.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset name
        table: Validation results table name

    Returns:
        Configured FastAPI application
    """
    app = FastAPI(
        title="Data Validation Dashboard",
        description="Web UI for viewing BigQuery validation results",
        version="0.1.0",
    )

    # Initialize BigQuery client
    bq_client = ValidationResultsClient(project=project, dataset=dataset, table=table)

    # Static files directory
    static_dir = Path(__file__).parent / "static"

    # Mount static files
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/", response_class=HTMLResponse)
    async def serve_dashboard() -> HTMLResponse:
        """Serve the main dashboard HTML."""
        index_file = static_dir / "index.html"
        if index_file.exists():
            return HTMLResponse(content=index_file.read_text())
        return HTMLResponse(
            content="<h1>Dashboard not found. Please ensure static files are built.</h1>",
            status_code=404,
        )

    @app.get("/api/tables")
    async def list_tables() -> dict[str, list[str]]:
        """Get all unique validated table names."""
        try:
            tables = bq_client.list_tables()
            return {"tables": tables}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/results/latest/{table_name:path}")
    async def get_latest_result(table_name: str) -> dict[str, Any]:
        """Get the latest validation result for a specific table."""
        try:
            result = bq_client.get_latest_result(table_name)
            if result is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"No validation results found for table: {table_name}",
                )
            # Parse JSON fields
            if result.get("violations_json"):
                result["violations"] = json.loads(result["violations_json"])
            if result.get("metadata_json"):
                result["metadata"] = json.loads(result["metadata_json"])
            return {"result": _serialize_result(result)}
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/results")
    async def list_results(
        limit: int = Query(default=50, ge=1, le=500),
        status: str | None = Query(default=None),
    ) -> dict[str, list[dict[str, Any]]]:
        """Get recent validation results."""
        try:
            if status:
                results = bq_client.get_results_by_status(status, limit)
            else:
                results = bq_client.list_results(limit)
            return {"results": [_serialize_result(r) for r in results]}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/stats")
    async def get_stats() -> dict[str, Any]:
        """Get summary statistics."""
        try:
            stats = bq_client.get_summary_stats()
            return {"stats": _serialize_result(stats)}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    return app


def _serialize_result(result: dict[str, Any]) -> dict[str, Any]:
    """Serialize a result dict for JSON response.

    Converts datetime objects to ISO format strings.
    """
    serialized = {}
    for key, value in result.items():
        if hasattr(value, "isoformat"):
            serialized[key] = value.isoformat()
        elif isinstance(value, bytes):
            serialized[key] = value.decode("utf-8")
        else:
            serialized[key] = value
    return serialized


# Default app instance for uvicorn
app: FastAPI | None = None


def get_app() -> FastAPI:
    """Get or create the app instance (for CLI usage)."""
    global app
    if app is None:
        # Default configuration - will be overridden by CLI
        app = create_app(
            project="your-project",
            dataset="your_dataset",
            table="validation_results",
        )
    return app
