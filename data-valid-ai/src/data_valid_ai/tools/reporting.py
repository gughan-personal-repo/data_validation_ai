"""Reporting tool for validation results.

Generates validation reports in multiple formats:
Markdown, JSON, Slack blocks, and BigQuery logging.
"""

import json
from datetime import datetime, timezone
from typing import Any

from data_valid_ai.models.validation_result import ValidationResult


def generate_report(
    result: ValidationResult,
    format: str = "markdown",
) -> str:
    """Generate a validation report in the specified format.
    
    Args:
        result: Validation result to report
        format: Output format (markdown, json, slack, text)
        
    Returns:
        Formatted report string
    """
    if format == "markdown":
        return _generate_markdown_report(result)
    elif format == "json":
        return _generate_json_report(result)
    elif format == "slack":
        return _generate_slack_blocks(result)
    elif format == "text":
        return result.to_summary()
    else:
        raise ValueError(f"Unknown format: {format}")


def _generate_markdown_report(result: ValidationResult) -> str:
    """Generate Markdown format report."""
    status_emoji = {
        "passed": "✅",
        "failed": "❌",
        "warning": "⚠️",
        "skipped": "⏭️",
        "error": "💥",
    }
    emoji = status_emoji.get(result.status.value, "❓")

    lines = [
        f"# Validation Report",
        "",
        f"**Status**: {emoji} {result.status.value.upper()}",
        f"**Table**: `{result.table}`",
        f"**Layer**: {result.layer}",
        f"**Run ID**: `{result.run_id}`",
    ]

    # Add grain info if detected
    grain = result.metadata.get("grain_analysis")
    if grain and grain.get("grain_columns"):
        grain_cols = ", ".join(grain["grain_columns"])
        grain_type = grain.get("grain_type", "unknown")
        confidence = grain.get("overall_confidence", "unknown")
        lines.append(f"**Grain**: `[{grain_cols}]` ({grain_type}, {confidence})")

    lines.extend([
        "",
        "## Summary",
        "",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Rules Executed | {result.rules_executed} |",
        f"| Rules Passed | {result.rules_passed} |",
        f"| Rules Failed | {result.rules_failed} |",
        f"| Pass Rate | {result.pass_rate:.1f}% |",
    ])
    
    if result.duration_seconds:
        lines.append(f"| Duration | {result.duration_seconds:.2f}s |")
    
    if result.estimated_cost_usd:
        lines.append(f"| Estimated Cost | ${result.estimated_cost_usd:.4f} |")
    
    if result.violations:
        lines.extend([
            "",
            "## Violations",
            "",
        ])
        
        for v in result.violations:
            severity_emoji = {
                "critical": "🔴",
                "high": "🟠",
                "medium": "🟡",
                "low": "🔵",
            }
            v_emoji = severity_emoji.get(v.severity.lower(), "⚪")
            
            lines.extend([
                f"### {v_emoji} {v.rule_name} ({v.rule_id})",
                "",
                f"- **Severity**: {v.severity}",
                f"- **Message**: {v.message}",
            ])
            
            if v.expected is not None:
                lines.append(f"- **Expected**: {v.expected}")
            if v.actual is not None:
                lines.append(f"- **Actual**: {v.actual}")
            if v.row_count:
                lines.append(f"- **Affected Rows**: {v.row_count}")
            if v.remediation_suggestion:
                lines.append(f"- **Suggestion**: {v.remediation_suggestion}")
            
            lines.append("")
    
    lines.extend([
        "",
        "---",
        f"*Generated at {datetime.now(timezone.utc).isoformat()}*",
    ])
    
    return "\n".join(lines)


def _generate_json_report(result: ValidationResult) -> str:
    """Generate JSON format report."""
    report = {
        "run_id": result.run_id,
        "table": result.table,
        "layer": result.layer,
        "status": result.status.value,
        "passed": result.passed,
        "summary": {
            "rules_executed": result.rules_executed,
            "rules_passed": result.rules_passed,
            "rules_failed": result.rules_failed,
            "rules_skipped": result.rules_skipped,
            "pass_rate": result.pass_rate,
        },
        "performance": {
            "started_at": result.started_at.isoformat() if result.started_at else None,
            "completed_at": result.completed_at.isoformat() if result.completed_at else None,
            "duration_seconds": result.duration_seconds,
            "bytes_processed": result.bytes_processed,
            "estimated_cost_usd": result.estimated_cost_usd,
        },
        "violations": [
            {
                "rule_id": v.rule_id,
                "rule_name": v.rule_name,
                "severity": v.severity,
                "table": v.table,
                "column": v.column,
                "message": v.message,
                "expected": v.expected,
                "actual": v.actual,
                "row_count": v.row_count,
                "detected_at": v.detected_at.isoformat(),
            }
            for v in result.violations
        ],
        "metadata": result.metadata,
    }
    
    return json.dumps(report, indent=2, default=str)


def _generate_slack_blocks(result: ValidationResult) -> str:
    """Generate Slack Block Kit format."""
    status_emoji = {
        "passed": "✅",
        "failed": "❌",
        "warning": "⚠️",
        "skipped": "⏭️",
        "error": "💥",
    }
    emoji = status_emoji.get(result.status.value, "❓")
    
    # Build fields with grain info if available
    fields = [
        {"type": "mrkdwn", "text": f"*Layer:* {result.layer}"},
        {"type": "mrkdwn", "text": f"*Pass Rate:* {result.pass_rate:.1f}%"},
        {"type": "mrkdwn", "text": f"*Rules:* {result.rules_passed}/{result.rules_executed}"},
        {"type": "mrkdwn", "text": f"*Violations:* {len(result.violations)}"},
    ]

    grain = result.metadata.get("grain_analysis")
    if grain and grain.get("grain_columns"):
        grain_cols = ", ".join(grain["grain_columns"])
        fields.append({"type": "mrkdwn", "text": f"*Grain:* [{grain_cols}]"})

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{emoji} Validation {result.status.value.upper()}: {result.table}",
            }
        },
        {
            "type": "section",
            "fields": fields,
        },
    ]

    # Add violations (up to 5)
    for v in result.violations[:5]:
        blocks.append(v.to_slack_block())
    
    if len(result.violations) > 5:
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"_+{len(result.violations) - 5} more violations..._"
                }
            ]
        })
    
    return json.dumps({"blocks": blocks}, indent=2)


def log_to_bigquery(
    result: ValidationResult,
    project: str,
    dataset: str,
    table: str = "validation_results",
) -> None:
    """Log validation result to BigQuery table.
    
    Args:
        result: Validation result to log
        project: GCP project ID
        dataset: BigQuery dataset
        table: Destination table name
    """
    from google.cloud import bigquery
    
    client = bigquery.Client(project=project)
    table_id = f"{project}.{dataset}.{table}"
    
    row = {
        "run_id": result.run_id,
        "table": result.table,
        "layer": result.layer,
        "status": result.status.value,
        "passed": result.passed,
        "rules_executed": result.rules_executed,
        "rules_passed": result.rules_passed,
        "rules_failed": result.rules_failed,
        "pass_rate": result.pass_rate,
        "violation_count": len(result.violations),
        "duration_seconds": result.duration_seconds,
        "bytes_processed": result.bytes_processed,
        "estimated_cost_usd": result.estimated_cost_usd,
        "started_at": result.started_at.isoformat() if result.started_at else None,
        "completed_at": result.completed_at.isoformat() if result.completed_at else None,
        "violations_json": json.dumps([
            {
                "rule_id": v.rule_id,
                "severity": v.severity,
                "message": v.message,
            }
            for v in result.violations
        ]),
        "metadata_json": json.dumps(result.metadata),
    }
    
    errors = client.insert_rows_json(table_id, [row])
    
    if errors:
        raise RuntimeError(f"Failed to log to BigQuery: {errors}")
