"""Grain analysis models for table grain identification.

Represents the grain (what each row represents) of a BigQuery table,
combining signals from constraints, partition/clustering, cardinality
analysis, and naming patterns.
"""

from enum import Enum

from pydantic import BaseModel, Field


class GrainSignalSource(str, Enum):
    """Source of a grain detection signal."""

    PRIMARY_KEY = "primary_key"
    FOREIGN_KEY = "foreign_key"
    PARTITION_COLUMN = "partition_column"
    CLUSTERING_COLUMN = "clustering_column"
    CARDINALITY_ANALYSIS = "cardinality_analysis"
    NAMING_PATTERN = "naming_pattern"
    LLM_INFERENCE = "llm_inference"
    MANUAL_OVERRIDE = "manual_override"


class GrainConfidence(str, Enum):
    """Overall confidence level for grain identification."""

    CONFIRMED = "confirmed"  # Human confirmed or PK constraint
    HIGH = "high"            # Multiple strong signals agree
    MEDIUM = "medium"        # Some signals present
    LOW = "low"              # Inferred from weak signals
    INFERRED = "inferred"    # LLM inference only


class GrainType(str, Enum):
    """Type of grain key."""

    SINGLE = "single"        # Single column grain (e.g., customer_id)
    COMPOSITE = "composite"  # Multi-column grain (e.g., order_id + line_item_id)
    SURROGATE = "surrogate"  # Synthetic key (e.g., auto-increment, UUID)
    NATURAL = "natural"      # Natural business key
    UNKNOWN = "unknown"      # Could not determine


class GrainSignal(BaseModel):
    """A single signal contributing to grain detection."""

    source: GrainSignalSource = Field(
        ..., description="Source of this grain signal"
    )
    columns: list[str] = Field(
        ..., description="Columns identified by this signal"
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score (0-1)"
    )
    evidence: str = Field(
        ..., description="Explanation of why this signal was detected"
    )


class GrainAnalysis(BaseModel):
    """Complete grain analysis result for a table."""

    # Table identification
    table_fqn: str = Field(
        ..., description="Fully qualified table name (project.dataset.table)"
    )

    # Grain result
    grain_columns: list[str] = Field(
        default_factory=list,
        description="Columns that define the table grain"
    )
    grain_type: GrainType = Field(
        GrainType.UNKNOWN,
        description="Type of grain (single, composite, surrogate, natural)"
    )

    # Confidence
    overall_confidence: GrainConfidence = Field(
        GrainConfidence.INFERRED,
        description="Overall confidence level"
    )
    confidence_score: float = Field(
        0.0, ge=0.0, le=1.0,
        description="Numeric confidence score (0-1)"
    )

    # Signals
    signals: list[GrainSignal] = Field(
        default_factory=list,
        description="All signals contributing to grain identification"
    )

    # Statistics
    total_rows: int = Field(
        0, description="Total rows in the table"
    )
    distinct_grain_values: int = Field(
        0, description="Count of distinct grain column combinations"
    )
    duplicate_count: int = Field(
        0, description="Number of duplicate grain values"
    )
    null_grain_rows: int = Field(
        0, description="Rows where grain columns have NULL values"
    )

    # LLM reasoning
    llm_reasoning: str | None = Field(
        None, description="LLM explanation when inference was used"
    )

    # Human confirmation
    human_confirmed: bool = Field(
        False, description="Whether a human has confirmed this grain"
    )

    # Cache validation
    schema_hash: str | None = Field(
        None, description="Hash of schema for cache invalidation"
    )

    @property
    def is_unique(self) -> bool:
        """Check if grain is unique (no duplicates)."""
        return self.duplicate_count == 0

    @property
    def has_nulls(self) -> bool:
        """Check if grain has NULL values."""
        return self.null_grain_rows > 0

    @property
    def grain_description(self) -> str:
        """Get human-readable grain description."""
        if not self.grain_columns:
            return "Unknown grain"

        cols = ", ".join(self.grain_columns)
        return f"{self.grain_type.value} grain: [{cols}]"


class GrainCacheEntry(BaseModel):
    """Cached grain analysis for a table."""

    table_fqn: str = Field(
        ..., description="Fully qualified table name"
    )
    grain_analysis: GrainAnalysis = Field(
        ..., description="Cached grain analysis"
    )
    is_manual_override: bool = Field(
        False, description="Whether this is a manual override (never auto-invalidate)"
    )
    schema_hash: str = Field(
        ..., description="Schema hash when cached (for invalidation)"
    )
    cached_at: str = Field(
        ..., description="ISO timestamp when cached"
    )
