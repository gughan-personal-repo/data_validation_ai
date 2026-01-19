"""Web UI module for the validation dashboard.

This module provides a modern web interface for viewing validation results
stored in BigQuery.

Usage:
    # Start the dashboard server via CLI
    data-valid-ai dashboard --project my-project --dataset my_dataset --port 8080

    # Or programmatically
    from data_valid_ai.web import create_app
    import uvicorn

    app = create_app(project="my-project", dataset="my_dataset")
    uvicorn.run(app, host="0.0.0.0", port=8080)
"""

from data_valid_ai.web.app import create_app
from data_valid_ai.web.bq_client import ValidationResultsClient

__all__ = ["create_app", "ValidationResultsClient"]
