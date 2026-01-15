"""Validation result model."""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, computed_field

from data_valid_ai.models.violation import Violation


class ValidationStatus(str, Enum):
    """Overall validation status."""
    
    PASSED = "passed"
    FAILED = "failed"
    WARNING = "warning"
    SKIPPED = "skipped"
    ERROR = "error"


class ValidationResult(BaseModel):
    """Result of a validation run."""
    
    # Identification
    run_id: str = Field(..., description="Unique run identifier")
    table: str = Field(..., description="Fully qualified table name")
    layer: str = Field(..., description="Data layer (bronze/silver/gold)")
    
    # Status
    status: ValidationStatus = Field(..., description="Overall validation status")
    
    # Results
    violations: list[Violation] = Field(default_factory=list, description="List of violations")
    rules_executed: int = Field(0, description="Number of rules executed")
    rules_passed: int = Field(0, description="Number of rules passed")
    rules_failed: int = Field(0, description="Number of rules failed")
    rules_skipped: int = Field(0, description="Number of rules skipped")
    
    # Performance
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = Field(None)
    duration_seconds: float | None = Field(None)
    
    # Cost tracking
    bytes_processed: int | None = Field(None, description="Total bytes processed")
    estimated_cost_usd: float | None = Field(None, description="Estimated cost in USD")
    
    # Context
    metadata: dict = Field(default_factory=dict, description="Additional metadata")
    
    @computed_field
    @property
    def passed(self) -> bool:
        """Check if validation passed (no critical failures)."""
        return self.status in (ValidationStatus.PASSED, ValidationStatus.WARNING)
    
    @computed_field
    @property
    def has_critical_violations(self) -> bool:
        """Check if there are critical violations."""
        return any(v.severity == "critical" for v in self.violations)
    
    @computed_field
    @property
    def pass_rate(self) -> float:
        """Calculate pass rate as percentage."""
        total = self.rules_passed + self.rules_failed
        if total == 0:
            return 100.0
        return (self.rules_passed / total) * 100
    
    def complete(self) -> None:
        """Mark validation as complete and calculate duration."""
        self.completed_at = datetime.now(timezone.utc)
        self.duration_seconds = (self.completed_at - self.started_at).total_seconds()
    
    def to_summary(self) -> str:
        """Generate human-readable summary."""
        status_emoji = {
            "passed": "✅",
            "failed": "❌",
            "warning": "⚠️",
            "skipped": "⏭️",
            "error": "💥",
        }
        emoji = status_emoji.get(self.status.value, "❓")
        
        lines = [
            f"{emoji} Validation {self.status.value.upper()}",
            f"Table: {self.table} ({self.layer})",
            f"Rules: {self.rules_passed}/{self.rules_executed} passed ({self.pass_rate:.1f}%)",
        ]
        
        if self.violations:
            lines.append(f"Violations: {len(self.violations)}")
        
        if self.duration_seconds:
            lines.append(f"Duration: {self.duration_seconds:.2f}s")
        
        if self.estimated_cost_usd:
            lines.append(f"Cost: ${self.estimated_cost_usd:.4f}")
        
        return "\n".join(lines)
