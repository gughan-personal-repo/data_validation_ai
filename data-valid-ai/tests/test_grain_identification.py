"""Tests for grain identification skill."""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from data_valid_ai.models.grain import (
    GrainAnalysis,
    GrainCacheEntry,
    GrainConfidence,
    GrainSignal,
    GrainSignalSource,
    GrainType,
)
from data_valid_ai.tools.grain_identification import (
    consolidate_signals,
    detect_grain_from_naming_patterns,
    format_grain_for_display,
    _determine_grain_type,
    _score_to_confidence,
    GRAIN_NAMING_PATTERNS,
    SIGNAL_CONFIDENCE,
)


class TestGrainModels:
    """Tests for grain Pydantic models."""

    def test_grain_signal_creation(self):
        """Test creating a GrainSignal."""
        signal = GrainSignal(
            source=GrainSignalSource.PRIMARY_KEY,
            columns=["customer_id"],
            confidence=1.0,
            evidence="Primary key constraint on customer_id",
        )

        assert signal.source == GrainSignalSource.PRIMARY_KEY
        assert signal.columns == ["customer_id"]
        assert signal.confidence == 1.0
        assert "Primary key" in signal.evidence

    def test_grain_analysis_creation(self):
        """Test creating a GrainAnalysis."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["order_id", "line_item_id"],
            grain_type=GrainType.COMPOSITE,
            overall_confidence=GrainConfidence.HIGH,
            confidence_score=0.85,
            total_rows=1000,
            distinct_grain_values=1000,
            duplicate_count=0,
            null_grain_rows=0,
        )

        assert analysis.table_fqn == "project.dataset.table"
        assert len(analysis.grain_columns) == 2
        assert analysis.grain_type == GrainType.COMPOSITE
        assert analysis.is_unique
        assert not analysis.has_nulls

    def test_grain_analysis_properties(self):
        """Test GrainAnalysis computed properties."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["id"],
            grain_type=GrainType.SINGLE,
            overall_confidence=GrainConfidence.CONFIRMED,
            confidence_score=1.0,
            total_rows=100,
            distinct_grain_values=99,
            duplicate_count=1,
            null_grain_rows=2,
        )

        assert not analysis.is_unique  # Has duplicates
        assert analysis.has_nulls  # Has null rows
        assert "single grain" in analysis.grain_description.lower()

    def test_grain_cache_entry(self):
        """Test GrainCacheEntry model."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["id"],
        )

        entry = GrainCacheEntry(
            table_fqn="project.dataset.table",
            grain_analysis=analysis,
            is_manual_override=True,
            schema_hash="abc123",
            cached_at="2024-01-01T00:00:00Z",
        )

        assert entry.is_manual_override
        assert entry.schema_hash == "abc123"


class TestSignalConsolidation:
    """Tests for signal consolidation logic."""

    def test_consolidate_single_pk_signal(self):
        """Test that a single PK signal is definitive."""
        signals = [
            GrainSignal(
                source=GrainSignalSource.PRIMARY_KEY,
                columns=["customer_id"],
                confidence=1.0,
                evidence="PK constraint",
            )
        ]

        columns, score = consolidate_signals(signals)

        assert columns == ["customer_id"]
        assert score == 1.0

    def test_consolidate_manual_override(self):
        """Test that manual override takes precedence."""
        signals = [
            GrainSignal(
                source=GrainSignalSource.NAMING_PATTERN,
                columns=["order_id"],
                confidence=0.7,
                evidence="Pattern match",
            ),
            GrainSignal(
                source=GrainSignalSource.MANUAL_OVERRIDE,
                columns=["customer_id", "order_date"],
                confidence=1.0,
                evidence="Manual override",
            ),
        ]

        columns, score = consolidate_signals(signals)

        assert columns == ["customer_id", "order_date"]
        assert score == 1.0

    def test_consolidate_multiple_signals(self):
        """Test consolidating multiple agreeing signals."""
        signals = [
            GrainSignal(
                source=GrainSignalSource.CLUSTERING_COLUMN,
                columns=["customer_id"],
                confidence=0.7,
                evidence="Clustering",
            ),
            GrainSignal(
                source=GrainSignalSource.NAMING_PATTERN,
                columns=["customer_id"],
                confidence=0.8,
                evidence="Pattern match",
            ),
            GrainSignal(
                source=GrainSignalSource.CARDINALITY_ANALYSIS,
                columns=["customer_id"],
                confidence=0.9,
                evidence="High cardinality",
            ),
        ]

        columns, score = consolidate_signals(signals)

        assert "customer_id" in columns
        # Combined confidence should be high
        assert score >= 0.9

    def test_consolidate_empty_signals(self):
        """Test handling empty signal list."""
        columns, score = consolidate_signals([])

        assert columns == []
        assert score == 0.0


class TestGrainTypeDetection:
    """Tests for grain type determination."""

    def test_single_column_grain(self):
        """Test detection of single column grain."""
        signals = [
            GrainSignal(
                source=GrainSignalSource.NAMING_PATTERN,
                columns=["id"],
                confidence=0.8,
                evidence="Pattern",
            )
        ]

        grain_type = _determine_grain_type(["id"], signals)
        assert grain_type == GrainType.SINGLE

    def test_composite_grain(self):
        """Test detection of composite grain."""
        signals = []
        grain_type = _determine_grain_type(["order_id", "line_item_id"], signals)
        assert grain_type == GrainType.COMPOSITE

    def test_surrogate_key_detection(self):
        """Test detection of surrogate keys."""
        signals = []

        # UUID pattern
        grain_type = _determine_grain_type(["user_uuid"], signals)
        assert grain_type == GrainType.SURROGATE

        # SK suffix
        grain_type = _determine_grain_type(["customer_sk"], signals)
        assert grain_type == GrainType.SURROGATE

    def test_unknown_grain(self):
        """Test unknown grain type for empty columns."""
        grain_type = _determine_grain_type([], [])
        assert grain_type == GrainType.UNKNOWN


class TestConfidenceScoring:
    """Tests for confidence score to level conversion."""

    def test_confirmed_confidence(self):
        """Test confirmed confidence level."""
        assert _score_to_confidence(1.0) == GrainConfidence.CONFIRMED

    def test_high_confidence(self):
        """Test high confidence level."""
        assert _score_to_confidence(0.85) == GrainConfidence.HIGH

    def test_medium_confidence(self):
        """Test medium confidence level."""
        assert _score_to_confidence(0.65) == GrainConfidence.MEDIUM

    def test_low_confidence(self):
        """Test low confidence level."""
        assert _score_to_confidence(0.45) == GrainConfidence.LOW

    def test_inferred_confidence(self):
        """Test inferred (very low) confidence level."""
        assert _score_to_confidence(0.2) == GrainConfidence.INFERRED


class TestNamingPatterns:
    """Tests for naming pattern detection."""

    def test_id_suffix_pattern(self):
        """Test *_id suffix pattern matching."""
        # The pattern should match columns ending with _id
        id_pattern = r"_id$"
        assert any(p[0] == id_pattern for p in GRAIN_NAMING_PATTERNS)

    def test_pk_prefix_pattern(self):
        """Test pk_* prefix pattern matching."""
        pk_pattern = r"^pk_"
        assert any(p[0] == pk_pattern for p in GRAIN_NAMING_PATTERNS)

    def test_pattern_confidence_ordering(self):
        """Test that explicit PK patterns have highest confidence."""
        pk_patterns = [
            (p, c) for p, c in GRAIN_NAMING_PATTERNS
            if "pk" in p.lower()
        ]
        other_patterns = [
            (p, c) for p, c in GRAIN_NAMING_PATTERNS
            if "pk" not in p.lower()
        ]

        if pk_patterns and other_patterns:
            max_pk_conf = max(c for _, c in pk_patterns)
            max_other_conf = max(c for _, c in other_patterns)
            # PK patterns should have at least equal confidence
            assert max_pk_conf >= max_other_conf


class TestSignalConfidence:
    """Tests for signal confidence values."""

    def test_pk_has_highest_confidence(self):
        """Test that PRIMARY_KEY has confidence 1.0."""
        assert SIGNAL_CONFIDENCE[GrainSignalSource.PRIMARY_KEY] == 1.0

    def test_manual_override_has_highest_confidence(self):
        """Test that MANUAL_OVERRIDE has confidence 1.0."""
        assert SIGNAL_CONFIDENCE[GrainSignalSource.MANUAL_OVERRIDE] == 1.0

    def test_clustering_higher_than_partition(self):
        """Test that clustering has higher confidence than partition."""
        assert (
            SIGNAL_CONFIDENCE[GrainSignalSource.CLUSTERING_COLUMN]
            > SIGNAL_CONFIDENCE[GrainSignalSource.PARTITION_COLUMN]
        )


class TestDisplayFormatting:
    """Tests for grain display formatting."""

    def test_format_grain_with_columns(self):
        """Test formatting grain analysis with columns."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["customer_id"],
            grain_type=GrainType.SINGLE,
            overall_confidence=GrainConfidence.HIGH,
            confidence_score=0.9,
        )

        output = format_grain_for_display(analysis)

        assert "customer_id" in output
        assert "HIGH" in output
        assert "single" in output.lower()

    def test_format_grain_with_duplicates(self):
        """Test formatting includes duplicate warning."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["id"],
            duplicate_count=10,
        )

        output = format_grain_for_display(analysis)

        assert "10" in output
        assert "duplicate" in output.lower()

    def test_format_grain_with_nulls(self):
        """Test formatting includes null warning."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["id"],
            null_grain_rows=5,
        )

        output = format_grain_for_display(analysis)

        assert "5" in output
        assert "null" in output.lower()

    def test_format_grain_human_confirmed(self):
        """Test formatting shows human confirmation."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["id"],
            human_confirmed=True,
        )

        output = format_grain_for_display(analysis)

        assert "confirmed" in output.lower()

    def test_format_unknown_grain(self):
        """Test formatting when no grain detected."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=[],
        )

        output = format_grain_for_display(analysis)

        assert "unknown" in output.lower()


class TestCacheInvalidation:
    """Tests for cache invalidation logic."""

    def test_cache_entry_serialization(self):
        """Test that cache entries can be serialized to JSON."""
        analysis = GrainAnalysis(
            table_fqn="project.dataset.table",
            grain_columns=["id"],
            grain_type=GrainType.SINGLE,
            signals=[
                GrainSignal(
                    source=GrainSignalSource.PRIMARY_KEY,
                    columns=["id"],
                    confidence=1.0,
                    evidence="PK",
                )
            ],
        )

        entry = GrainCacheEntry(
            table_fqn="project.dataset.table",
            grain_analysis=analysis,
            is_manual_override=False,
            schema_hash="abc123",
            cached_at="2024-01-01T00:00:00Z",
        )

        # Should serialize without error
        json_str = json.dumps(entry.model_dump(), default=str)
        assert "project.dataset.table" in json_str
        assert "abc123" in json_str

    def test_cache_entry_deserialization(self):
        """Test that cache entries can be deserialized from JSON."""
        data = {
            "table_fqn": "project.dataset.table",
            "grain_analysis": {
                "table_fqn": "project.dataset.table",
                "grain_columns": ["id"],
                "grain_type": "single",
                "overall_confidence": "high",
                "confidence_score": 0.9,
                "signals": [],
                "total_rows": 100,
                "distinct_grain_values": 100,
                "duplicate_count": 0,
                "null_grain_rows": 0,
                "llm_reasoning": None,
                "human_confirmed": False,
                "schema_hash": "abc123",
            },
            "is_manual_override": False,
            "schema_hash": "abc123",
            "cached_at": "2024-01-01T00:00:00Z",
        }

        entry = GrainCacheEntry(**data)
        assert entry.table_fqn == "project.dataset.table"
        assert entry.grain_analysis.grain_columns == ["id"]
