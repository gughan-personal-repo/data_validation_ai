# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

AI-powered data validation framework for BigQuery medallion architecture (Bronze → Silver → Gold) on Vertex AI. Uses 3 AI agents for reasoning tasks and 6 deterministic skills for validation logic.

## Development Commands

All commands run from `data-valid-ai/` directory:

```bash
cd data-valid-ai

# Install with dev dependencies
pip install -e ".[dev]"

# Run all tests
pytest

# Run single test file
pytest tests/test_cost_estimation.py

# Run single test
pytest tests/test_cost_estimation.py::TestCostEstimation::test_check_query_efficiency_select_star -v

# Linting
ruff check src/

# Type checking
mypy src/
```

## CLI Commands

```bash
# Validate a BigQuery table
data-valid-ai validate project.dataset.table --layer silver

# Estimate query cost
data-valid-ai check-cost "SELECT * FROM table"

# Show partition stats
data-valid-ai partitions project.dataset.table

# Configure settings
data-valid-ai configure
```

## Architecture

### Three-Agent Model
- **OrchestratorAgent** (`agents/orchestrator.py`): Central coordinator using Gemini. Runs left-shift validation (pre-execution checks), delegates to skills, determines pass/fail
- **AnomalyAgent** (`agents/anomaly.py`): Statistical analysis using Gemini Deep Think for pattern/trend detection
- **RemediationAgent** (`agents/remediation.py`): Root cause analysis, generates fix proposals (human-in-the-loop, never auto-applies)

### Six Deterministic Skills (`tools/`)
- **cost_estimation**: Dry run → cost calculation → budget check
- **partition_validation**: Partition config, pruning efficiency, hot partition detection
- **schema_validation**: Schema drift detection, type validation
- **quality_check**: Executes SQL-based validation rules from YAML configs
- **reconciliation**: Cross-layer row count/aggregate comparison
- **reporting**: Report generation in multiple formats

### Validation Flow
1. **Left-shift gate** (pre-execution): Cost, partition, schema checks
2. **Quality validation**: Runs rules from `config/rules/{layer}_rules.yaml`
3. **Status determination**: PASS/WARN/FAIL based on violation severity
4. **LLM summary**: Optional Gemini-powered analysis of findings

### Rule System
Rules defined in YAML at `src/data_valid_ai/config/rules/`:
- `bronze_rules.yaml`: Ingestion quality (schema drift, null rows, freshness)
- `silver_rules.yaml`: Data quality (completeness, uniqueness, format, range)
- `gold_rules.yaml`: Business rules (KPIs, aggregations, dimensions)

Rule model (`models/rule.py`): Pydantic model with severity levels (critical/high/medium/low), SQL templates, thresholds, and dependency chains.

### Key Models
- `Rule`: Validation rule definition with SQL template and thresholds
- `ValidationResult`: Aggregated run results with pass rate
- `Violation`: Individual rule failure with severity and context

### Vertex AI Integration
- `vertex/gemini_client.py`: Wrapper for Gemini API calls
- `vertex/config.py`: Configuration management for GCP project/location
- Supports local, hybrid, and remote execution modes
