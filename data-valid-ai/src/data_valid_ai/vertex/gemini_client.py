"""Vertex AI Gemini client for agent reasoning.

Provides LLM capabilities for agents to interpret data,
generate insights, and make decisions about data quality.

Uses the new Google GenAI SDK (google-genai) for Vertex AI integration.
"""

import json
import logging
import time
from typing import Any

from google import genai
from google.genai import types

from data_valid_ai.constants import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
    MAX_RETRIES,
    RETRY_BASE_DELAY_SECONDS,
    RETRY_MAX_DELAY_SECONDS,
)

logger = logging.getLogger(__name__)


class GeminiClient:
    """Client for Gemini model interactions.
    
    Provides a simple interface for agents to use Gemini
    for reasoning and natural language generation.
    
    Uses a fixed system instruction that establishes the AI as a
    data quality expert for BigQuery medallion architecture.
    """
    
    # Static system instruction - defines the AI's role and behavior
    # This is applied to ALL generations for consistent behavior
    SYSTEM_INSTRUCTION = """You are a data quality expert specializing in BigQuery and medallion architecture (Bronze/Silver/Gold layers).

Your responsibilities:
- Analyze data validation results and identify root causes
- Interpret statistical findings (distributions, outliers, drift)
- Suggest actionable fixes using BigQuery SQL syntax
- Provide concise, actionable recommendations

Guidelines:
- Be concise and direct
- Always use BigQuery SQL syntax when providing code
- Focus on actionable insights, not generic advice
- Consider data pipeline implications in your analysis
- Prioritize data integrity and accuracy"""
    
    def __init__(
        self,
        project: str,
        location: str = "us-central1",
        model_name: str = DEFAULT_GEMINI_MODEL,
        system_instruction: str | None = None,
    ) -> None:
        """Initialize Gemini client.
        
        Args:
            project: GCP project ID
            location: GCP region
            model_name: Gemini model to use
            system_instruction: Optional override for system instruction.
                               If not provided, uses the class default.
        """
        self.project = project
        self.location = location
        self.model_name = model_name
        self.system_instruction = system_instruction or self.SYSTEM_INSTRUCTION
        
        # Initialize Google GenAI client for Vertex AI
        self.client = genai.Client(
            vertexai=True,
            project=project,
            location=location,
        )
    
    def generate(
        self,
        prompt: str,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> str:
        """Generate text response from Gemini with retry logic.

        The system instruction is passed with each request for consistent behavior.
        Implements exponential backoff for transient failures.

        Args:
            prompt: User prompt
            temperature: Creativity (0-1, lower = more deterministic)
            max_tokens: Max response length

        Returns:
            Generated text response

        Raises:
            Exception: If all retries are exhausted
        """
        last_exception = None

        for attempt in range(MAX_RETRIES):
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                        system_instruction=self.system_instruction,
                    ),
                )
                return response.text

            except Exception as e:
                last_exception = e
                if attempt < MAX_RETRIES - 1:
                    # Exponential backoff with jitter
                    delay = min(
                        RETRY_BASE_DELAY_SECONDS * (2 ** attempt),
                        RETRY_MAX_DELAY_SECONDS
                    )
                    logger.warning(
                        f"Gemini API call failed (attempt {attempt + 1}/{MAX_RETRIES}): {e}. "
                        f"Retrying in {delay:.1f}s..."
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"Gemini API call failed after {MAX_RETRIES} attempts: {e}")

        raise last_exception
    
    def analyze_data(
        self,
        data: dict[str, Any],
        question: str,
        context: str = "",
    ) -> str:
        """Analyze data and answer a question about it.

        Args:
            data: Data to analyze (will be formatted as JSON)
            question: Question to answer
            context: Additional context

        Returns:
            Analysis response as plain text
        """
        # Format data as readable text, not JSON blob
        data_text = self._format_data_as_text(data)

        prompt = f"""{context}

{data_text}

{question}"""

        return self.generate(prompt)

    def _format_data_as_text(self, data: dict[str, Any]) -> str:
        """Format data dict as readable text instead of JSON.

        Args:
            data: Data dictionary

        Returns:
            Human-readable text representation
        """
        lines = []

        # Basic info
        if "table" in data:
            lines.append(f"Table: {data['table']}")
        if "layer" in data:
            lines.append(f"Layer: {data['layer']}")
        if "status" in data:
            lines.append(f"Status: {data['status']}")

        # Stats
        if "rules_executed" in data:
            lines.append(f"Rules: {data.get('rules_passed', 0)}/{data['rules_executed']} passed")
        if "pass_rate_percent" in data:
            lines.append(f"Pass rate: {data['pass_rate_percent']:.1f}%")

        # Violations
        violations = data.get("violations", [])
        if violations:
            lines.append(f"\nViolations ({len(violations)}):")
            for v in violations:
                lines.append(f"- {v.get('rule_name', 'Unknown')}: {v.get('message', '')}")
                if v.get("column"):
                    lines.append(f"  Column: {v['column']}")
                if v.get("severity"):
                    lines.append(f"  Severity: {v['severity']}")
                if v.get("row_count"):
                    lines.append(f"  Affected rows: {v['row_count']}")
                if v.get("sample_violations"):
                    lines.append(f"  Samples: {v['sample_violations']}")

        # Schema if present
        schema = data.get("table_schema", [])
        if schema:
            lines.append(f"\nSchema ({len(schema)} columns):")
            for col in schema[:10]:
                lines.append(f"- {col.get('column')}: {col.get('type')}")

        return "\n".join(lines)
    
    def suggest_fix(
        self,
        violation: dict[str, Any],
        table_schema: list[dict] | None = None,
    ) -> dict[str, Any]:
        """Suggest a fix for a data violation.

        Args:
            violation: Violation details
            table_schema: Optional table schema for context

        Returns:
            Fix suggestion with SQL if applicable
        """
        schema_context = ""
        if table_schema:
            schema_context = f"\nTable Schema:\n{json.dumps(table_schema, indent=2)}"

        prompt = f"""Suggest a fix for this data violation.

Violation:
- Rule: {violation.get('rule_name', 'Unknown')}
- Severity: {violation.get('severity', 'Unknown')}
- Table: {violation.get('table', 'Unknown')}
- Message: {violation.get('message', 'No message')}
- Affected Rows: {violation.get('row_count', 'Unknown')}
{schema_context}

Provide:
1. Root cause analysis (1-2 sentences)
2. Recommended fix approach
3. SQL to fix (if applicable, use BigQuery syntax)
4. Risk level (low/medium/high)

Format your response as JSON:
{{
    "root_cause": "...",
    "fix_approach": "...",
    "fix_sql": "..." or null,
    "risk_level": "low|medium|high",
    "requires_manual_review": true|false
}}"""

        response = self.generate(prompt, temperature=0.1)

        return self._parse_json_response(response, {
            "root_cause": response,
            "fix_approach": "Manual review required",
            "fix_sql": None,
            "risk_level": "high",
            "requires_manual_review": True,
        })

    def _parse_json_response(
        self,
        response: str,
        fallback: dict[str, Any],
    ) -> dict[str, Any]:
        """Parse JSON from LLM response with multiple fallback strategies.

        Args:
            response: Raw LLM response text
            fallback: Default dict to return if parsing fails

        Returns:
            Parsed JSON dict or fallback
        """
        import re

        # Strategy 1: Try direct JSON parse (response is pure JSON)
        try:
            return json.loads(response.strip())
        except json.JSONDecodeError:
            pass

        # Strategy 2: Extract JSON from markdown code block
        code_block_match = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', response)
        if code_block_match:
            try:
                return json.loads(code_block_match.group(1))
            except json.JSONDecodeError:
                pass

        # Strategy 3: Find first complete JSON object
        json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', response)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        # Strategy 4: Greedy match for nested objects
        json_match = re.search(r'\{[\s\S]*\}', response)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                logger.warning(f"Failed to parse JSON from response: {response[:200]}...")

        return fallback
    
    def interpret_anomaly(
        self,
        stats: dict[str, Any],
        anomaly_type: str,
    ) -> str:
        """Interpret an anomaly detection result.

        Args:
            stats: Statistical analysis results
            anomaly_type: Type of anomaly (outlier, drift, trend_break, distribution)

        Returns:
            Human-readable interpretation
        """
        prompt = f"""Interpret this {anomaly_type} detection result.

Statistics:
```json
{json.dumps(stats, indent=2, default=str)}
```

Provide:
1. What the anomaly means in plain language
2. Possible business causes
3. Recommended action (investigate, ignore, alert)

Keep your response concise (2-3 sentences per point)."""

        return self.generate(prompt)


# Singleton instance for reuse
_client: GeminiClient | None = None


def get_gemini_client(
    project: str | None = None,
    location: str = "us-central1",
    model_name: str = DEFAULT_GEMINI_MODEL,
) -> GeminiClient:
    """Get or create GeminiClient singleton.
    
    Args:
        project: GCP project (uses env if not provided)
        location: GCP region
        model_name: Gemini model
        
    Returns:
        GeminiClient instance
    """
    global _client
    
    if _client is None:
        import os
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        if not proj:
            raise ValueError("Project required. Set GOOGLE_CLOUD_PROJECT or pass project=")
        _client = GeminiClient(project=proj, location=location, model_name=model_name)
    
    return _client
