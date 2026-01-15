"""Violation model for validation failures."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class Violation(BaseModel):
    """A single validation rule violation."""
    
    rule_id: str = Field(..., description="ID of the violated rule")
    rule_name: str = Field(..., description="Name of the violated rule")
    severity: str = Field(..., description="Severity of the violation")
    
    # Context
    table: str = Field(..., description="Fully qualified table name")
    column: str | None = Field(None, description="Affected column, if applicable")
    partition: str | None = Field(None, description="Affected partition, if applicable")
    
    # Details
    message: str = Field(..., description="Human-readable violation message")
    expected: Any = Field(None, description="Expected value or condition")
    actual: Any = Field(None, description="Actual value found")
    
    # Affected data
    row_count: int | None = Field(None, description="Number of affected rows")
    sample_values: list[Any] = Field(default_factory=list, description="Sample of violating values")
    
    # Remediation
    remediation_suggestion: str | None = Field(None, description="Suggested fix")
    remediation_sql: str | None = Field(None, description="SQL to fix the issue")
    
    # Metadata
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
    def to_slack_block(self) -> dict[str, Any]:
        """Convert to Slack block format for notifications."""
        severity_emoji = {
            "critical": "🔴",
            "high": "🟠",
            "medium": "🟡",
            "low": "🔵",
        }
        emoji = severity_emoji.get(self.severity.lower(), "⚪")
        
        return {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"{emoji} *{self.rule_name}* ({self.rule_id})\n"
                        f"Table: `{self.table}`\n"
                        f"{self.message}"
            }
        }
