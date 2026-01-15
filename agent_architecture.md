# Data Validation Agent Architecture for Vertex AI

A multi-agent system design for automated data quality validation in BigQuery medallion architecture, with **left-shift validation** for pre-execution quality gates.

---

## Architecture Overview

This framework uses a **3-agent + 6-skill** architecture optimized for cost and latency:

| Component | Type | Model | Purpose |
|-----------|------|-------|---------|
| Orchestrator | Agent | Gemini | Workflow coordination, pass/fail decisions |
| Anomaly Detection | Agent | Gemini Deep Think | Statistical reasoning, pattern detection |
| Remediation | Agent | Gemini | Root cause analysis, fix proposals |
| Cost Estimation | Skill | Deterministic | Dry run, budget validation |
| Partition Validation | Skill | Deterministic | Partition config, hot partition detection |
| Schema Validation | Skill | Deterministic | Schema drift, type validation |
| Quality Check | Skill | Deterministic | SQL rule execution |
| Reconciliation | Skill | Deterministic | Cross-layer comparison |
| Reporting | Skill | Deterministic | Report generation |

**Why Skills over Agents?** Skills are deterministic functions that don't require LLM reasoning. Using skills for validation logic reduces:
- **Cost**: ~$0.02-0.10 per run vs $0.10-0.50 with 9 agents
- **Latency**: 5-10s vs 15-30s
- **Maintenance**: Standard functions vs prompt engineering

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                                    TRIGGERS                                          │
│         Pub/Sub  │  Cloud Scheduler  │  dbt/Dataform  │  CI/CD Pipeline             │
└─────────────────────────────────────────┬───────────────────────────────────────────┘
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              ORCHESTRATOR AGENT                                      │
│                                 (Gemini Pro)                                         │
│                                                                                      │
│  ┌─────────────────────────────────────────────────────────────────────────────┐    │
│  │                              SKILLS                                          │    │
│  │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐        │    │
│  │  │    Cost      │ │  Partition   │ │   Schema     │ │   Quality    │        │    │
│  │  │  Estimation  │ │  Validation  │ │  Validation  │ │    Check     │        │    │
│  │  └──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘        │    │
│  │  ┌──────────────┐ ┌──────────────┐                                          │    │
│  │  │ Reconcilia-  │ │  Reporting   │                                          │    │
│  │  │    tion      │ │              │                                          │    │
│  │  └──────────────┘ └──────────────┘                                          │    │
│  └─────────────────────────────────────────────────────────────────────────────┘    │
└───────────────────────────────────────┬─────────────────────────────────────────────┘
                                        │
          ┌─────────────────────────────┼─────────────────────────────┐
          ▼                             ▼                             ▼
┌──────────────────┐         ┌──────────────────┐         ┌──────────────────┐
│  ANOMALY AGENT   │         │ REMEDIATION AGENT│         │   MCP SERVERS    │
│ (Gemini Deep     │         │ (Gemini Pro)     │         │                  │
│     Think)       │         │                  │         │ • BigQuery MCP   │
│                  │         │ • Root cause     │         │ • Slack MCP      │
│ • Statistical    │         │ • Fix suggestion │         │ • GitHub MCP     │
│   analysis       │         │ • Ticket create  │         │                  │
│ • Trend detection│         │                  │         │                  │
└──────────────────┘         └──────────────────┘         └──────────────────┘
```

---

## Left-Shift Validation Philosophy

**Left-shift validation** catches issues **before** data is written, reducing costly remediation:

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│                           LEFT-SHIFT VALIDATION GATE                                │
│                          (Pre-Execution Checkpoint)                                 │
└────────────────────────────────────────────────────────────────────────────────────┘
                                       │
     ┌─────────────────────────────────┼─────────────────────────────────┐
     ▼                                 ▼                                 ▼
┌────────────┐                  ┌────────────┐                  ┌────────────┐
│   COST     │                  │ PARTITION  │                  │  SCHEMA    │
│ ESTIMATION │                  │ VALIDATION │                  │ VALIDATION │
│   SKILL    │                  │   SKILL    │                  │   SKILL    │
│            │                  │            │                  │            │
│ Dry run →  │                  │ Pruning?   │                  │ Drift?     │
│ Budget OK? │                  │ Hot parts? │                  │ Types OK?  │
└─────┬──────┘                  └─────┬──────┘                  └─────┬──────┘
      │                               │                               │
      └───────────────────────────────┼───────────────────────────────┘
                                      ▼
                            ┌──────────────────┐
                            │  GATE DECISION   │
                            │                  │
                            │ PASS │ WARN │ FAIL│
                            └────────┬─────────┘
                                     │
              ┌──────────────────────┼──────────────────────┐
              ▼                      ▼                      ▼
         ┌─────────┐           ┌─────────┐           ┌─────────┐
         │  PASS   │           │  WARN   │           │  FAIL   │
         │         │           │         │           │         │
         │Proceed  │           │Proceed  │           │ Block   │
         │to load  │           │+ Alert  │           │+ Alert  │
         └─────────┘           └─────────┘           └─────────┘
```

---

## Agent Definitions

### 1. Orchestrator Agent

**Purpose**: Central coordinator that manages validation workflows, delegates to skills, and makes pass/fail decisions.

| Attribute | Details |
|-----------|---------|
| **Model** | Gemini Pro |
| **Role** | Workflow coordination, skill invocation, status determination |
| **Location** | `agents/orchestrator.py` |

**Capabilities**:
- Runs left-shift validation gate (cost, partition, schema)
- Executes quality rules from YAML configuration
- Auto-generates validation rules from PK/FK constraints
- Generates LLM-powered summaries with actionable recommendations
- Determines PASS/WARN/FAIL status based on violation severity

**Implementation**:
```python
from data_valid_ai.agents.orchestrator import OrchestratorAgent

agent = OrchestratorAgent(project="my-project", use_llm=True)
result = agent.validate_table(
    dataset="my_dataset",
    table="my_table",
    layer="silver",
    budget_usd=5.0,
    auto_detect_keys=True,
)

print(result.status)        # PASSED | WARNING | FAILED
print(result.violations)    # List of Violation objects
print(result.pass_rate)     # e.g., 95.0
```

---

### 2. Anomaly Detection Agent

**Purpose**: Statistical analysis and pattern detection using extended reasoning.

| Attribute | Details |
|-----------|---------|
| **Model** | Gemini Deep Think |
| **Role** | Distribution analysis, outlier detection, trend breaks |
| **Location** | `agents/anomaly.py` |

**Capabilities**:
- Analyze value distributions across time periods
- Detect statistical outliers using z-scores
- Identify trend breaks and seasonality changes
- Detect data drift between training and production

---

### 3. Remediation Agent

**Purpose**: Root cause analysis and fix proposal generation (human-in-the-loop).

| Attribute | Details |
|-----------|---------|
| **Model** | Gemini Pro |
| **Role** | Diagnose failures, propose fixes, create tickets |
| **Location** | `agents/remediation.py` |

**Capabilities**:
- Analyze validation failures to determine root cause
- Generate specific SQL fixes for each violation
- Create JIRA/GitHub tickets for tracking
- **Never auto-applies fixes** - requires human approval

**Remediation Workflow**:
```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│   VALIDATION     │     │   REMEDIATION    │     │     HUMAN        │
│     FAILS        │────▶│     AGENT        │────▶│    APPROVAL      │
└──────────────────┘     └──────────────────┘     └────────┬─────────┘
                                │                          │
                                ▼                          ▼
                         ┌─────────────┐           ┌─────────────┐
                         │  PROPOSAL   │           │   APPLY     │
                         │             │           │             │
                         │ • Root cause│           │ Execute fix │
                         │ • Fix SQL   │           │ only after  │
                         │ • Impact    │           │ approval    │
                         └─────────────┘           └─────────────┘
```

---

## Skill Definitions

### 1. Cost Estimation Skill

**Purpose**: Estimate query costs using BigQuery dry run before execution.

| Attribute | Details |
|-----------|---------|
| **Type** | Deterministic |
| **Location** | `tools/cost_estimation.py` |

**Functions**:
```python
from data_valid_ai.tools.cost_estimation import estimate_cost, check_query_efficiency

# Check query efficiency (no API call)
efficiency = check_query_efficiency("SELECT * FROM my_table")
# Returns: {"is_efficient": False, "issues": ["SELECT * detected"], ...}

# Estimate cost via dry run
result = estimate_cost(query, project="my-project", budget_usd=5.0)
# Returns: CostEstimate with bytes_processed, estimated_cost_usd, recommendation
```

**Validation Rules**:
| Rule ID | Rule Name | Description |
|---------|-----------|-------------|
| COST-001 | Budget Threshold | Query cost must be ≤ configured budget |
| COST-002 | Full Table Scan | Warn if no partition pruning |
| COST-003 | SELECT * Detection | Flag queries selecting all columns |
| COST-004 | Cross-Join Alert | Detect expensive cross joins |

---

### 2. Partition Validation Skill

**Purpose**: Validate partition configuration and detect hot partitions.

| Attribute | Details |
|-----------|---------|
| **Type** | Deterministic |
| **Location** | `tools/partition_validation.py` |

**Functions**:
```python
from data_valid_ai.tools.partition_validation import (
    validate_partition_key,
    get_partition_stats,
)

# Validate partition configuration
config = validate_partition_key(project, dataset, table)
# Returns: {"is_valid": True, "partition_column": "event_date", ...}

# Get partition statistics
stats = get_partition_stats(project, dataset, table)
# Returns: PartitionStats with partition_count, hot_partitions, issues
```

**Validation Rules**:
| Rule ID | Rule Name | Description |
|---------|-----------|-------------|
| PART-001 | Partition Key Exists | Table should be partitioned |
| PART-002 | Partition Type Valid | Column is DATE/TIMESTAMP/INT64 |
| PART-003 | Hot Partition Detection | No partition > 10x average size |
| PART-004 | Empty Partition Alert | Flag partitions with 0 rows |

---

### 3. Schema Validation Skill

**Purpose**: Detect schema drift and validate data types.

| Attribute | Details |
|-----------|---------|
| **Type** | Deterministic |
| **Location** | `tools/schema_validation.py` |

**Functions**:
```python
from data_valid_ai.tools.schema_validation import (
    validate_schema,
    get_table_constraints,
    generate_key_validation_rules,
)

# Validate schema against expected
result = validate_schema(project, dataset, table, expected_schema)

# Get PK/FK constraints from INFORMATION_SCHEMA
constraints = get_table_constraints(project, dataset, table)
# Returns: TableConstraints with primary_key_columns, foreign_keys

# Auto-generate validation rules from constraints
rules = generate_key_validation_rules(project, dataset, table, constraints)
```

---

### 4. Quality Check Skill

**Purpose**: Execute SQL-based validation rules from YAML configuration.

| Attribute | Details |
|-----------|---------|
| **Type** | Deterministic |
| **Location** | `tools/quality_check.py` |

**Functions**:
```python
from data_valid_ai.tools.quality_check import run_quality_check

# Execute a validation rule
result = run_quality_check(project, dataset, table, rule)
# Returns: QualityCheckResult with passed, violation_count, sample_values
```

**Rule Configuration** (`config/rules/silver_rules.yaml`):
```yaml
rules:
  - id: SLV-CMP-001
    name: Required Field Completeness
    description: Critical fields must not be null
    severity: high
    sql_template: |
      SELECT COUNT(*) as violation_count
      FROM `{project}.{dataset}.{table}`
      WHERE {column} IS NULL
    parameters:
      column: customer_id
    threshold: 0
```

---

### 5. Reconciliation Skill

**Purpose**: Cross-layer row count and aggregate comparison.

| Attribute | Details |
|-----------|---------|
| **Type** | Deterministic |
| **Location** | `tools/reconciliation.py` |

---

### 6. Reporting Skill

**Purpose**: Generate validation reports in multiple formats.

| Attribute | Details |
|-----------|---------|
| **Type** | Deterministic |
| **Location** | `tools/reporting.py` |

**Supported Formats**: Markdown, JSON, Slack message

---

## MCP Integration

The framework uses Model Context Protocol (MCP) for standardized tool integration:

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              ORCHESTRATOR AGENT                                      │
│                                (MCP Client)                                          │
└───────────────────────────────────────┬─────────────────────────────────────────────┘
                                        │ MCP Protocol (JSON-RPC)
        ┌───────────────┬───────────────┼───────────────┬───────────────┐
        ▼               ▼               ▼               ▼               ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│   BigQuery   │ │     MCP      │ │    Slack     │ │    GitHub    │ │   GCP Ops    │
│  MCP Server  │ │   Toolbox    │ │  MCP Server  │ │  MCP Server  │ │  MCP Server  │
├──────────────┤ ├──────────────┤ ├──────────────┤ ├──────────────┤ ├──────────────┤
│ • Query data │ │ • AlloyDB    │ │ • Alerts     │ │ • Issues     │ │ • Logging    │
│ • Schema     │ │ • Spanner    │ │ • Reports    │ │ • PR review  │ │ • Metrics    │
│ • Dry run    │ │ • Cloud SQL  │ │              │ │              │ │              │
└──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘
```

**MCP Client** (`mcp/bigquery_mcp.py`):
```python
from data_valid_ai.mcp import get_bigquery_mcp_client

client = get_bigquery_mcp_client(project="my-project")
schema = client.get_table_schema(dataset="my_dataset", table="my_table")
stats = client.get_table_storage_info(dataset="my_dataset", table="my_table")
```

---

## Validation Rules by Layer

### Bronze Layer (Ingestion Quality)
| Category | Focus |
|----------|-------|
| Schema | Drift detection, data types, nested structures |
| Ingestion | Row count, partition completeness, null rows |
| Freshness | Staleness, arrival windows, gaps |
| Source Fidelity | Checksums, encoding, truncation |

### Silver Layer (Data Quality)
| Category | Focus |
|----------|-------|
| Completeness | Required fields, conditional nullability |
| Uniqueness | Primary keys, duplicates, near-duplicates |
| Referential Integrity | Foreign keys, orphans, lookups |
| Format | Dates, emails, phones, URLs, currency codes |
| Range/Boundary | Numeric limits, date ranges, string lengths |

### Gold Layer (Business Rules)
| Category | Focus |
|----------|-------|
| Business Rules | KPIs, pricing, tax calculations |
| Aggregation | Sum/count reconciliation, percentages |
| Dimensional Integrity | Hierarchy validity, conformed dimensions |
| Statistical | Distribution, outliers, drift |

---

## Execution Modes

| Mode | Orchestrator Location | Use Case | Latency |
|------|----------------------|----------|---------|
| **Local** | Python SDK on developer machine | Development, debugging | <2s |
| **Hybrid** | Local orchestrator → Remote agents | Development with full capabilities | 2-5s |
| **Remote** | Vertex AI Agent Engine | Production, CI/CD | 5-15s |

**Configuration**:
```yaml
execution:
  mode: local  # local | hybrid | remote
  agent_engine_endpoint: projects/xxx/locations/us-central1/agents/yyy
```

---

## Project Structure

```
data-valid-ai/
├── src/data_valid_ai/
│   ├── agents/
│   │   ├── orchestrator.py      # Main coordinator (Gemini Pro)
│   │   ├── anomaly.py           # Statistical analysis (Gemini Deep Think)
│   │   └── remediation.py       # Root cause & fixes (Gemini Pro)
│   │
│   ├── tools/                   # Deterministic skills
│   │   ├── cost_estimation.py   # Budget validation
│   │   ├── partition_validation.py
│   │   ├── schema_validation.py
│   │   ├── quality_check.py     # SQL rule execution
│   │   ├── reconciliation.py
│   │   └── reporting.py
│   │
│   ├── mcp/
│   │   └── bigquery_mcp.py      # BigQuery MCP client wrapper
│   │
│   ├── config/rules/
│   │   ├── bronze_rules.yaml
│   │   ├── silver_rules.yaml
│   │   └── gold_rules.yaml
│   │
│   ├── models/
│   │   ├── rule.py              # Rule definition
│   │   ├── validation_result.py # Aggregated results
│   │   └── violation.py         # Individual failures
│   │
│   ├── vertex/
│   │   ├── config.py            # GCP configuration
│   │   └── gemini_client.py     # Gemini API wrapper
│   │
│   └── cli.py                   # CLI entry point
│
└── tests/
    ├── test_cost_estimation.py
    └── test_layer_selection.py
```

---

## CLI Usage

```bash
# Validate a BigQuery table
data-valid-ai validate project.dataset.table --layer silver

# Estimate query cost
data-valid-ai check-cost "SELECT * FROM table"

# Show partition statistics
data-valid-ai partitions project.dataset.table

# Configure settings
data-valid-ai configure

# Start MCP server (Phase 2)
data-valid-ai serve
```

---

## Cost & Performance

| Metric | Old (9 Agents) | New (3 Agents + Skills) |
|--------|----------------|-------------------------|
| LLM Calls per Run | 9 | 1-3 |
| Latency | 15-30s | 5-10s |
| Cost per Run | ~$0.10-0.50 | ~$0.02-0.10 |
| Maintenance | High (custom tools) | Low (MCP standard) |

---

## Security & Governance

| Concern | Solution |
|---------|----------|
| Cost control | Budget gates block expensive queries |
| Data access | Workload Identity, VPC Service Controls |
| Authentication | OAuth2/OIDC via MCP |
| Audit | All actions logged to Cloud Logging |
| Least privilege | Per-agent IAM roles |

---

## Related Documents

| Document | Description |
|----------|-------------|
| [final_architecture.md](final_architecture.md) | Detailed architecture with MCP integration |
| [data_validation_rules.md](data_validation_rules.md) | Complete rule catalog (120+ rules) |
| [research/agent_vs_skills_analysis.md](research/agent_vs_skills_analysis.md) | Agent/skill decision rationale |
| [research/mcp_integration_analysis.md](research/mcp_integration_analysis.md) | MCP server capabilities |
