"""Constants and configuration defaults for data-valid-ai.

Centralizes magic numbers and configuration values that were previously
scattered throughout the codebase.
"""

# Model Configuration
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_TOKENS = 2048

# Retry Configuration
MAX_RETRIES = 3
RETRY_BASE_DELAY_SECONDS = 1.0
RETRY_MAX_DELAY_SECONDS = 10.0

# Partition Validation Thresholds
HOT_PARTITION_MULTIPLIER = 10  # Partition is "hot" if >10x average size
PARTITION_COUNT_WARNING = 4000  # BigQuery limit is 4000 partitions

# Anomaly Detection Thresholds
OUTLIER_IQR_MULTIPLIER = 1.5  # Standard IQR multiplier for outlier detection
DRIFT_THRESHOLD = 2.0  # Standard deviations for drift detection

# Cost Estimation
DEFAULT_BUDGET_USD = 5.0
COST_WARNING_THRESHOLD = 0.8  # Warn at 80% of budget
BIGQUERY_COST_PER_TB = 5.0  # $5 per TB scanned

# Query Limits
MAX_SAMPLE_VIOLATIONS = 10  # Max rows to return for violation samples
MAX_VIOLATIONS_FOR_LLM = 10  # Max violations to send to LLM for summary

# Validation
VALID_PARTITION_TYPES = ["DATE", "DATETIME", "TIMESTAMP", "INT64"]
