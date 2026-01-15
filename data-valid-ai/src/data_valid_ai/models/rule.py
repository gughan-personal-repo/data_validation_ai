"""Rule model for data validation."""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RuleSeverity(str, Enum):
    """Severity levels for validation rules."""
    
    CRITICAL = "critical"  # Blocks pipeline
    HIGH = "high"          # Requires immediate attention
    MEDIUM = "medium"      # Should be addressed
    LOW = "low"            # Informational


class RuleLayer(str, Enum):
    """Data layer for rule application."""
    
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    CROSS_LAYER = "cross_layer"


class Rule(BaseModel):
    """A data validation rule definition."""
    
    id: str = Field(..., description="Unique rule identifier (e.g., SLV-CMP-001)")
    name: str = Field(..., description="Human-readable rule name")
    description: str = Field(..., description="Detailed rule description")
    severity: RuleSeverity = Field(..., description="Rule severity level")
    layer: RuleLayer = Field(..., description="Applicable data layer")
    category: str = Field(..., description="Rule category (e.g., Schema, Completeness)")
    
    # Execution
    sql_template: str | None = Field(None, description="SQL template for rule check")
    parameters: dict[str, Any] = Field(default_factory=dict, description="Rule parameters")
    
    # Thresholds
    threshold: float | None = Field(None, description="Threshold value for rule")
    threshold_operator: str = Field(">=", description="Comparison operator")
    
    # Dependencies
    depends_on: list[str] = Field(default_factory=list, description="Rule IDs this rule depends on")
    skip_if_failed: list[str] = Field(default_factory=list, description="Skip if these rules failed")
    
    # Metadata
    enabled: bool = Field(True, description="Whether rule is enabled")
    tags: list[str] = Field(default_factory=list, description="Rule tags for filtering")
    
    # Pydantic v2 configuration
    model_config = ConfigDict(use_enum_values=True)

    def should_block_pipeline(self) -> bool:
        """Check if rule failure should block pipeline."""
        return self.severity == RuleSeverity.CRITICAL
