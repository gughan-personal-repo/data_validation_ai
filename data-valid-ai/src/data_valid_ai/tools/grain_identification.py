"""Grain identification skill for BigQuery tables.

Detects what each row represents (the grain) by combining multiple signals:
- Primary key constraints from INFORMATION_SCHEMA
- Partition and clustering column metadata
- Column naming patterns (*_id, *_key, pk_*, etc.)
- Statistical cardinality analysis
- LLM inference when explicit signals are missing

The identified grain provides context to existing validation rules
and is displayed to the user for transparency.
"""

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google.cloud import bigquery

from data_valid_ai.models.grain import (
    GrainAnalysis,
    GrainCacheEntry,
    GrainConfidence,
    GrainSignal,
    GrainSignalSource,
    GrainType,
)

logger = logging.getLogger(__name__)

# Confidence scores for different signal sources
SIGNAL_CONFIDENCE = {
    GrainSignalSource.PRIMARY_KEY: 1.0,
    GrainSignalSource.MANUAL_OVERRIDE: 1.0,
    GrainSignalSource.CLUSTERING_COLUMN: 0.7,
    GrainSignalSource.PARTITION_COLUMN: 0.6,
    GrainSignalSource.NAMING_PATTERN: 0.7,  # Base, adjusted by pattern type
    GrainSignalSource.CARDINALITY_ANALYSIS: 0.8,  # Adjusted by uniqueness ratio
    GrainSignalSource.LLM_INFERENCE: 0.6,
    GrainSignalSource.FOREIGN_KEY: 0.4,  # FK columns often not part of grain
}

# Naming patterns that suggest grain columns (pattern -> confidence multiplier)
GRAIN_NAMING_PATTERNS = [
    (r"^pk_", 1.0),           # pk_ prefix (explicit primary key)
    (r"_pk$", 1.0),           # _pk suffix
    (r"^id$", 0.9),           # Exact 'id' column
    (r"_id$", 0.8),           # *_id suffix (very common)
    (r"_key$", 0.8),          # *_key suffix
    (r"^key_", 0.7),          # key_ prefix
    (r"_uuid$", 0.7),         # *_uuid suffix
    (r"^uuid$", 0.7),         # Exact 'uuid'
    (r"_code$", 0.6),         # *_code suffix (sometimes grain)
    (r"_num$", 0.5),          # *_num suffix (sometimes grain)
    (r"_number$", 0.5),       # *_number suffix
]

# Cache directory
CACHE_DIR = Path.home() / ".data-valid-ai" / "grain_cache"


def identify_grain(
    project: str,
    dataset: str,
    table: str,
    use_cache: bool = True,
    use_llm: bool = True,
) -> GrainAnalysis:
    """Identify the grain (what each row represents) of a BigQuery table.

    Combines multiple signals to detect grain:
    1. Primary key constraints (definitive if present)
    2. Partition and clustering columns
    3. Column naming patterns
    4. Statistical cardinality analysis
    5. LLM inference (when confidence is low)

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        use_cache: Whether to use cached results
        use_llm: Whether to use LLM inference when confidence is low

    Returns:
        GrainAnalysis with identified grain and supporting signals
    """
    table_fqn = f"{project}.{dataset}.{table}"

    # Check cache first
    if use_cache:
        cached = load_grain_cache(project, dataset, table)
        if cached:
            logger.debug(f"Using cached grain for {table_fqn}")
            return cached.grain_analysis

    # Get schema hash for cache validation
    schema_hash = _compute_schema_hash(project, dataset, table)

    # Collect signals from all sources
    signals: list[GrainSignal] = []

    # 1. Check for explicit primary key constraint
    pk_signal = detect_grain_from_constraints(project, dataset, table)
    if pk_signal:
        signals.append(pk_signal)

    # 2. Get partition and clustering columns
    partition_signal, clustering_signals = detect_grain_from_partition_clustering(
        project, dataset, table
    )
    if partition_signal:
        signals.append(partition_signal)
    signals.extend(clustering_signals)

    # 3. Check naming patterns
    naming_signals = detect_grain_from_naming_patterns(project, dataset, table)
    signals.extend(naming_signals)

    # Consolidate signals to get candidate grain columns
    grain_columns, confidence_score = consolidate_signals(signals)

    # 4. Statistical validation of candidates
    if grain_columns:
        stats_signal, stats = detect_grain_statistical(
            project, dataset, table, grain_columns
        )
        if stats_signal:
            signals.append(stats_signal)
            # Update stats for result
            total_rows = stats.get("total_rows", 0)
            distinct_count = stats.get("distinct_count", 0)
            duplicate_count = stats.get("duplicate_count", 0)
            null_count = stats.get("null_count", 0)
        else:
            total_rows = distinct_count = duplicate_count = null_count = 0
    else:
        total_rows = distinct_count = duplicate_count = null_count = 0

    # Re-consolidate with stats signal
    grain_columns, confidence_score = consolidate_signals(signals)

    # 5. LLM inference if confidence is low
    llm_reasoning = None
    if use_llm and confidence_score < 0.6 and not grain_columns:
        llm_signal, llm_reasoning = infer_grain_with_llm(
            project, dataset, table, signals
        )
        if llm_signal:
            signals.append(llm_signal)
            grain_columns, confidence_score = consolidate_signals(signals)

    # Determine grain type
    grain_type = _determine_grain_type(grain_columns, signals)

    # Determine overall confidence level
    overall_confidence = _score_to_confidence(confidence_score)

    # Build result
    analysis = GrainAnalysis(
        table_fqn=table_fqn,
        grain_columns=grain_columns,
        grain_type=grain_type,
        overall_confidence=overall_confidence,
        confidence_score=confidence_score,
        signals=signals,
        total_rows=total_rows,
        distinct_grain_values=distinct_count,
        duplicate_count=duplicate_count,
        null_grain_rows=null_count,
        llm_reasoning=llm_reasoning,
        human_confirmed=False,
        schema_hash=schema_hash,
    )

    # Cache the result
    if use_cache:
        save_grain_cache(project, dataset, table, analysis, schema_hash)

    return analysis


def detect_grain_from_constraints(
    project: str,
    dataset: str,
    table: str,
) -> GrainSignal | None:
    """Detect grain from primary key constraints.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name

    Returns:
        GrainSignal if primary key found, None otherwise
    """
    client = bigquery.Client(project=project)

    pk_query = f"""
    SELECT kcu.column_name
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.TABLE_CONSTRAINTS` tc
    JOIN `{project}.{dataset}.INFORMATION_SCHEMA.KEY_COLUMN_USAGE` kcu
      ON tc.constraint_name = kcu.constraint_name
    WHERE tc.table_name = '{table}'
      AND tc.constraint_type = 'PRIMARY KEY'
    ORDER BY kcu.ordinal_position
    """

    try:
        results = list(client.query(pk_query).result())
        pk_columns = [row["column_name"] for row in results]

        if pk_columns:
            return GrainSignal(
                source=GrainSignalSource.PRIMARY_KEY,
                columns=pk_columns,
                confidence=SIGNAL_CONFIDENCE[GrainSignalSource.PRIMARY_KEY],
                evidence=f"Primary key constraint on columns: {', '.join(pk_columns)}",
            )
    except Exception as e:
        logger.debug(f"Failed to get PK constraints: {e}")

    return None


def detect_grain_from_partition_clustering(
    project: str,
    dataset: str,
    table: str,
) -> tuple[GrainSignal | None, list[GrainSignal]]:
    """Detect grain signals from partition and clustering columns.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name

    Returns:
        Tuple of (partition_signal, list_of_clustering_signals)
    """
    client = bigquery.Client(project=project)

    query = f"""
    SELECT
        column_name,
        data_type,
        is_partitioning_column,
        clustering_ordinal_position
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}'
      AND (is_partitioning_column = 'YES' OR clustering_ordinal_position IS NOT NULL)
    ORDER BY clustering_ordinal_position
    """

    partition_signal = None
    clustering_signals = []

    try:
        results = list(client.query(query).result())

        partition_cols = []
        clustering_cols = []

        for row in results:
            if row["is_partitioning_column"] == "YES":
                partition_cols.append(row["column_name"])
            if row["clustering_ordinal_position"] is not None:
                clustering_cols.append(row["column_name"])

        if partition_cols:
            partition_signal = GrainSignal(
                source=GrainSignalSource.PARTITION_COLUMN,
                columns=partition_cols,
                confidence=SIGNAL_CONFIDENCE[GrainSignalSource.PARTITION_COLUMN],
                evidence=f"Table partitioned on: {', '.join(partition_cols)}",
            )

        if clustering_cols:
            # Clustering columns often represent grain or part of it
            clustering_signals.append(
                GrainSignal(
                    source=GrainSignalSource.CLUSTERING_COLUMN,
                    columns=clustering_cols,
                    confidence=SIGNAL_CONFIDENCE[GrainSignalSource.CLUSTERING_COLUMN],
                    evidence=f"Table clustered on: {', '.join(clustering_cols)}",
                )
            )

    except Exception as e:
        logger.debug(f"Failed to get partition/clustering info: {e}")

    return partition_signal, clustering_signals


def detect_grain_from_naming_patterns(
    project: str,
    dataset: str,
    table: str,
) -> list[GrainSignal]:
    """Detect grain candidates from column naming patterns.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name

    Returns:
        List of GrainSignal for columns matching grain patterns
    """
    client = bigquery.Client(project=project)

    query = f"""
    SELECT column_name, data_type
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}'
    """

    signals = []

    try:
        results = list(client.query(query).result())

        for row in results:
            col_name = row["column_name"]
            col_lower = col_name.lower()

            for pattern, multiplier in GRAIN_NAMING_PATTERNS:
                if re.search(pattern, col_lower):
                    base_confidence = SIGNAL_CONFIDENCE[GrainSignalSource.NAMING_PATTERN]
                    adjusted_confidence = base_confidence * multiplier

                    signals.append(
                        GrainSignal(
                            source=GrainSignalSource.NAMING_PATTERN,
                            columns=[col_name],
                            confidence=adjusted_confidence,
                            evidence=f"Column '{col_name}' matches grain pattern '{pattern}'",
                        )
                    )
                    break  # Only use first matching pattern per column

    except Exception as e:
        logger.debug(f"Failed to get column names: {e}")

    return signals


def detect_grain_statistical(
    project: str,
    dataset: str,
    table: str,
    candidate_columns: list[str],
) -> tuple[GrainSignal | None, dict[str, Any]]:
    """Validate grain candidates using cardinality analysis.

    Checks if the candidate columns are actually unique or near-unique.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        candidate_columns: Columns to check for uniqueness

    Returns:
        Tuple of (GrainSignal if valid, stats dict)
    """
    if not candidate_columns:
        return None, {}

    client = bigquery.Client(project=project)

    # Build column list for GROUP BY
    cols_sql = ", ".join(f"`{c}`" for c in candidate_columns)
    null_check = " OR ".join(f"`{c}` IS NULL" for c in candidate_columns)

    # Build CONCAT expression for distinct count
    concat_expr = ", ".join(f"CAST(`{c}` AS STRING)" for c in candidate_columns)

    query = f"""
    WITH stats AS (
        SELECT
            COUNT(*) as total_rows,
            COUNT(DISTINCT CONCAT({concat_expr})) as distinct_count,
            COUNTIF({null_check}) as null_count
        FROM `{project}.{dataset}.{table}`
    ),
    duplicates AS (
        SELECT COUNT(*) as dup_count
        FROM (
            SELECT {cols_sql}, COUNT(*) as cnt
            FROM `{project}.{dataset}.{table}`
            GROUP BY {cols_sql}
            HAVING COUNT(*) > 1
        )
    )
    SELECT
        s.total_rows,
        s.distinct_count,
        s.null_count,
        d.dup_count as duplicate_count
    FROM stats s, duplicates d
    """

    try:
        results = list(client.query(query).result())
        if not results:
            return None, {}

        row = dict(results[0])
        total_rows = row.get("total_rows", 0)
        distinct_count = row.get("distinct_count", 0)
        duplicate_count = row.get("duplicate_count", 0)
        null_count = row.get("null_count", 0)

        stats = {
            "total_rows": total_rows,
            "distinct_count": distinct_count,
            "duplicate_count": duplicate_count,
            "null_count": null_count,
        }

        if total_rows == 0:
            return None, stats

        # Calculate uniqueness ratio
        uniqueness_ratio = distinct_count / total_rows if total_rows > 0 else 0

        # High uniqueness (>99%) suggests these are good grain candidates
        if uniqueness_ratio >= 0.99:
            confidence = SIGNAL_CONFIDENCE[GrainSignalSource.CARDINALITY_ANALYSIS]
            # Adjust confidence based on uniqueness
            adjusted_confidence = confidence * min(uniqueness_ratio, 1.0)

            signal = GrainSignal(
                source=GrainSignalSource.CARDINALITY_ANALYSIS,
                columns=candidate_columns,
                confidence=adjusted_confidence,
                evidence=(
                    f"Cardinality analysis: {distinct_count:,}/{total_rows:,} "
                    f"unique ({uniqueness_ratio:.1%}), {duplicate_count} duplicates"
                ),
            )
            return signal, stats

        elif uniqueness_ratio >= 0.95:
            # Still reasonable but lower confidence
            confidence = SIGNAL_CONFIDENCE[GrainSignalSource.CARDINALITY_ANALYSIS] * 0.7

            signal = GrainSignal(
                source=GrainSignalSource.CARDINALITY_ANALYSIS,
                columns=candidate_columns,
                confidence=confidence,
                evidence=(
                    f"Near-unique cardinality: {distinct_count:,}/{total_rows:,} "
                    f"({uniqueness_ratio:.1%}), {duplicate_count} duplicates - may need review"
                ),
            )
            return signal, stats

    except Exception as e:
        logger.warning(f"Failed to run cardinality analysis: {e}")

    return None, {}


def infer_grain_with_llm(
    project: str,
    dataset: str,
    table: str,
    existing_signals: list[GrainSignal],
) -> tuple[GrainSignal | None, str | None]:
    """Use LLM to infer grain when explicit signals are insufficient.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        existing_signals: Signals already collected

    Returns:
        Tuple of (GrainSignal if inferred, reasoning string)
    """
    try:
        from data_valid_ai.vertex.gemini_client import get_gemini_client

        client = bigquery.Client(project=project)

        # Get schema for context
        schema_query = f"""
        SELECT column_name, data_type, is_nullable
        FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
        WHERE table_name = '{table}'
        ORDER BY ordinal_position
        """
        schema_results = list(client.query(schema_query).result())
        schema = [
            {
                "column": row["column_name"],
                "type": row["data_type"],
                "nullable": row["is_nullable"],
            }
            for row in schema_results
        ]

        # Get sample data
        sample_query = f"""
        SELECT * FROM `{project}.{dataset}.{table}` LIMIT 5
        """
        sample_results = list(client.query(sample_query).result())
        samples = [dict(row) for row in sample_results]

        # Build context from existing signals
        signal_context = "\n".join([
            f"- {s.source.value}: {s.columns} (confidence: {s.confidence:.1%})"
            for s in existing_signals
        ])

        prompt = f"""Analyze this BigQuery table to identify its grain (what each row represents).

Table: {project}.{dataset}.{table}

Schema:
{json.dumps(schema, indent=2)}

Sample Data (5 rows):
{json.dumps(samples, indent=2, default=str)}

Existing Signals:
{signal_context if signal_context else "None detected"}

Based on the schema, sample data, and table name, identify:
1. Which column(s) define the grain (what makes each row unique)?
2. What type of grain is this (single column, composite, surrogate key, natural key)?
3. Your reasoning

Return JSON format:
{{
    "grain_columns": ["col1", "col2"],
    "grain_type": "single|composite|surrogate|natural",
    "reasoning": "Explanation..."
}}"""

        gemini = get_gemini_client(project=project)
        response = gemini.generate(prompt, temperature=0.1)

        # Parse response
        result = gemini._parse_json_response(response, {})

        if result and result.get("grain_columns"):
            columns = result["grain_columns"]
            reasoning = result.get("reasoning", "LLM inference")

            signal = GrainSignal(
                source=GrainSignalSource.LLM_INFERENCE,
                columns=columns,
                confidence=SIGNAL_CONFIDENCE[GrainSignalSource.LLM_INFERENCE],
                evidence=f"LLM inferred grain: {reasoning[:100]}",
            )
            return signal, reasoning

    except Exception as e:
        logger.warning(f"LLM grain inference failed: {e}")

    return None, None


def consolidate_signals(
    signals: list[GrainSignal],
) -> tuple[list[str], float]:
    """Consolidate signals to determine the most likely grain columns.

    Sums confidence per column and returns top candidates.

    Args:
        signals: All collected grain signals

    Returns:
        Tuple of (grain_columns, overall_confidence_score)
    """
    if not signals:
        return [], 0.0

    # Check for definitive sources first (PK or manual override)
    for signal in signals:
        if signal.source in (
            GrainSignalSource.PRIMARY_KEY,
            GrainSignalSource.MANUAL_OVERRIDE,
        ):
            return signal.columns, signal.confidence

    # Sum confidence per column
    column_scores: dict[str, float] = {}
    for signal in signals:
        for col in signal.columns:
            column_scores[col] = column_scores.get(col, 0) + signal.confidence

    if not column_scores:
        return [], 0.0

    # Sort by score
    sorted_cols = sorted(column_scores.items(), key=lambda x: -x[1])
    max_score = sorted_cols[0][1]

    # Take columns within 70% of highest score
    threshold = max_score * 0.7
    grain_columns = [col for col, score in sorted_cols if score >= threshold]

    # Overall confidence is normalized max score (capped at 1.0)
    # Multiple agreeing signals boost confidence
    confidence_score = min(max_score, 1.0)

    return grain_columns, confidence_score


def _determine_grain_type(
    columns: list[str],
    signals: list[GrainSignal],
) -> GrainType:
    """Determine the type of grain based on columns and signals.

    Args:
        columns: Identified grain columns
        signals: All signals

    Returns:
        GrainType enum value
    """
    if not columns:
        return GrainType.UNKNOWN

    # Check for surrogate key patterns
    col_lower = [c.lower() for c in columns]
    surrogate_patterns = ["uuid", "guid", "surrogate", "_sk", "auto_id"]
    if any(
        any(p in col for p in surrogate_patterns)
        for col in col_lower
    ):
        return GrainType.SURROGATE

    # Single vs composite
    if len(columns) == 1:
        return GrainType.SINGLE

    # Multiple columns = composite
    return GrainType.COMPOSITE


def _score_to_confidence(score: float) -> GrainConfidence:
    """Convert numeric confidence score to confidence level.

    Args:
        score: Numeric confidence (0-1)

    Returns:
        GrainConfidence enum value
    """
    if score >= 1.0:
        return GrainConfidence.CONFIRMED
    elif score >= 0.8:
        return GrainConfidence.HIGH
    elif score >= 0.6:
        return GrainConfidence.MEDIUM
    elif score >= 0.4:
        return GrainConfidence.LOW
    else:
        return GrainConfidence.INFERRED


def _compute_schema_hash(
    project: str,
    dataset: str,
    table: str,
) -> str:
    """Compute hash of table schema for cache invalidation.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name

    Returns:
        MD5 hash of schema
    """
    client = bigquery.Client(project=project)

    query = f"""
    SELECT column_name, data_type, ordinal_position
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}'
    ORDER BY ordinal_position
    """

    try:
        results = list(client.query(query).result())
        schema_str = json.dumps(
            [(r["column_name"], r["data_type"]) for r in results],
            sort_keys=True,
        )
        return hashlib.md5(schema_str.encode()).hexdigest()
    except Exception:
        return ""


def load_grain_cache(
    project: str,
    dataset: str,
    table: str,
) -> GrainCacheEntry | None:
    """Load cached grain analysis if valid.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name

    Returns:
        GrainCacheEntry if valid cache exists, None otherwise
    """
    cache_file = CACHE_DIR / f"{project}_{dataset}_{table}.json"

    if not cache_file.exists():
        return None

    try:
        with open(cache_file) as f:
            data = json.load(f)

        entry = GrainCacheEntry(**data)

        # Manual overrides never auto-invalidate
        if entry.is_manual_override:
            return entry

        # Check schema hash for invalidation
        current_hash = _compute_schema_hash(project, dataset, table)
        if current_hash and current_hash != entry.schema_hash:
            logger.debug(f"Cache invalidated for {table}: schema changed")
            cache_file.unlink()
            return None

        return entry

    except Exception as e:
        logger.debug(f"Failed to load grain cache: {e}")
        return None


def save_grain_cache(
    project: str,
    dataset: str,
    table: str,
    analysis: GrainAnalysis,
    schema_hash: str,
    is_manual_override: bool = False,
) -> None:
    """Save grain analysis to cache.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        analysis: Grain analysis to cache
        schema_hash: Current schema hash
        is_manual_override: Whether this is a manual override
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{project}_{dataset}_{table}.json"

    entry = GrainCacheEntry(
        table_fqn=f"{project}.{dataset}.{table}",
        grain_analysis=analysis,
        is_manual_override=is_manual_override,
        schema_hash=schema_hash,
        cached_at=datetime.now(timezone.utc).isoformat(),
    )

    try:
        with open(cache_file, "w") as f:
            json.dump(entry.model_dump(), f, indent=2, default=str)
        logger.debug(f"Cached grain analysis for {table}")
    except Exception as e:
        logger.warning(f"Failed to save grain cache: {e}")


def set_grain_override(
    project: str,
    dataset: str,
    table: str,
    grain_columns: list[str],
    grain_type: str = "composite",
) -> GrainAnalysis:
    """Set a manual grain override for a table.

    Manual overrides are never auto-invalidated by schema changes.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name
        grain_columns: Columns that define the grain
        grain_type: Type of grain (single, composite, surrogate, natural)

    Returns:
        GrainAnalysis with manual override
    """
    table_fqn = f"{project}.{dataset}.{table}"
    schema_hash = _compute_schema_hash(project, dataset, table)

    # Validate grain columns exist
    client = bigquery.Client(project=project)
    query = f"""
    SELECT column_name
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}'
    """
    results = list(client.query(query).result())
    existing_columns = {row["column_name"] for row in results}

    invalid_columns = set(grain_columns) - existing_columns
    if invalid_columns:
        raise ValueError(f"Columns not found in table: {invalid_columns}")

    # Run statistical validation
    _, stats = detect_grain_statistical(project, dataset, table, grain_columns)

    analysis = GrainAnalysis(
        table_fqn=table_fqn,
        grain_columns=grain_columns,
        grain_type=GrainType(grain_type),
        overall_confidence=GrainConfidence.CONFIRMED,
        confidence_score=1.0,
        signals=[
            GrainSignal(
                source=GrainSignalSource.MANUAL_OVERRIDE,
                columns=grain_columns,
                confidence=1.0,
                evidence="Manual override set by user",
            )
        ],
        total_rows=stats.get("total_rows", 0),
        distinct_grain_values=stats.get("distinct_count", 0),
        duplicate_count=stats.get("duplicate_count", 0),
        null_grain_rows=stats.get("null_count", 0),
        human_confirmed=True,
        schema_hash=schema_hash,
    )

    # Save with manual override flag
    save_grain_cache(
        project, dataset, table, analysis, schema_hash, is_manual_override=True
    )

    return analysis


def clear_grain_cache(
    project: str,
    dataset: str,
    table: str,
) -> bool:
    """Clear cached grain analysis for a table.

    Args:
        project: GCP project ID
        dataset: BigQuery dataset
        table: Table name

    Returns:
        True if cache was cleared, False if not found
    """
    cache_file = CACHE_DIR / f"{project}_{dataset}_{table}.json"

    if cache_file.exists():
        cache_file.unlink()
        logger.info(f"Cleared grain cache for {project}.{dataset}.{table}")
        return True

    return False


def format_grain_for_display(analysis: GrainAnalysis) -> str:
    """Format grain analysis for user display.

    Args:
        analysis: Grain analysis to format

    Returns:
        Human-readable formatted string
    """
    if not analysis.grain_columns:
        return "Grain: Unknown (no grain columns identified)"

    cols = ", ".join(analysis.grain_columns)
    conf = analysis.overall_confidence.value.upper()
    grain_type = analysis.grain_type.value

    lines = [
        f"Grain: [{cols}] ({grain_type})",
        f"Confidence: {conf} ({analysis.confidence_score:.0%})",
    ]

    if analysis.duplicate_count > 0:
        lines.append(f"Warning: {analysis.duplicate_count} duplicate grain values")

    if analysis.null_grain_rows > 0:
        lines.append(f"Warning: {analysis.null_grain_rows} rows with NULL grain")

    if analysis.human_confirmed:
        lines.append("(Human confirmed)")

    return "\n".join(lines)
