# AI-Powered Data Validation Framework
## Final Architecture for BigQuery Medallion Architecture on Vertex AI

---

## 📋 Executive Summary

This document defines an AI agent-based data validation framework for BigQuery medallion architecture (Bronze → Silver → Gold). The architecture uses:

- **3 AI Agents** for tasks requiring reasoning
- **6 Skills** for deterministic validation logic
- **MCP Servers** for standardized tool integrations
- **Left-Shift Validation** to catch issues before data loads

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                                    TRIGGERS                                          │
│         Pub/Sub  │  Cloud Scheduler  │  dbt/Dataform  │  CI/CD Pipeline             │
└─────────────────────────────────────────┬───────────────────────────────────────────┘
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              ORCHESTRATOR AGENT                                      │
│                              (Gemini 3 Pro)                                          │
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
│ (Gemini 3 Deep   │         │ (Gemini 3 Pro)   │         │                  │
│     Think)       │         │                  │         │ • BigQuery MCP   │
│                  │         │ • Root cause     │         │ • Slack MCP      │
│ • Statistical    │         │ • Fix suggestion │         │ • GitHub MCP     │
│   analysis       │         │ • Ticket create  │         │ • MCP Toolbox    │
│ • Trend detection│         │                  │         │ • GCP Ops MCP    │
│ • Drift detect   │         │                  │         │                  │
└──────────────────┘         └──────────────────┘         └──────────────────┘
                                        │
                                        ▼
                          ┌──────────────────────────┐
                          │     VALIDATION RESULTS   │
                          │                          │
                          │  BigQuery Results Table  │
                          │  Slack Notifications     │
                          │  GitHub/JIRA Tickets     │
                          │  Dashboards              │
                          └──────────────────────────┘
```

---

## 🎯 Left-Shift Validation Flow

Validation runs **before** data loads to prevent costly remediation:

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

## 🤖 Component Definitions

### Agents (Require AI Reasoning)

| Agent | Model | Purpose |
|-------|-------|---------|
| **Orchestrator** | Gemini 3 Pro | Workflow coordination, skill invocation, pass/fail decisions |
| **Anomaly Detection** | Gemini 3 Deep Think | Statistical reasoning, pattern interpretation, trend analysis |
| **Remediation** | Gemini 3 Pro | Root cause analysis, fix suggestions, ticket creation |

### Skills (Deterministic Logic)

| Skill | Purpose | MCP Integration |
|-------|---------|-----------------|
| **Cost Estimation** | Dry run → cost calc → budget check | Uses BigQuery MCP |
| **Partition Validation** | Check partition config, pruning, hot partitions | Uses BigQuery MCP |
| **Schema Validation** | Schema drift detection, type validation | Uses BigQuery MCP |
| **Quality Check** | Execute validation SQL rules | Uses BigQuery MCP |
| **Reconciliation** | Cross-layer row count/aggregate comparison | Uses BigQuery MCP + MCP Toolbox |
| **Reporting** | Generate reports in Markdown/Slack/JSON | Uses Slack MCP |

### MCP Servers (Standardized Integrations)

| MCP Server | Provider | Capabilities |
|------------|----------|--------------|
| **BigQuery MCP** | Google (Managed) | Query, schema introspection, dry run |
| **MCP Toolbox for Databases** | Google (Open Source) | AlloyDB, Spanner, Cloud SQL, Bigtable |
| **Slack MCP** | Slack Official | Send messages, alerts, read channels |
| **GitHub MCP** | Community | Create issues, PR comments |
| **GCP Ops MCP** | Google | Cloud Logging, Cloud Monitoring |

---

## 📊 Validation Rules by Layer

### Bronze Layer (19 Rules)
| Category | Focus |
|----------|-------|
| Schema | Drift detection, data types, nested structures |
| Ingestion | Row count, partition completeness, null rows |
| Freshness | Staleness, arrival windows, gaps |
| Source Fidelity | Checksums, encoding, truncation |

### Silver Layer (54 Rules)
| Category | Focus |
|----------|-------|
| Completeness | Required fields, conditional nullability |
| Uniqueness | Primary keys, duplicates, near-duplicates |
| Referential Integrity | Foreign keys, orphans, lookups |
| Format | Dates, emails, phones, URLs, currency codes |
| Range/Boundary | Numeric limits, date ranges, string lengths |
| Consistency | Start/end dates, calculated fields, cross-field logic |

### Gold Layer (47 Rules)
| Category | Focus |
|----------|-------|
| Business Rules | KPIs, pricing, tax calculations |
| Aggregation | Sum/count reconciliation, percentages |
| Dimensional Integrity | Hierarchy validity, conformed dimensions |
| Time-Series | Period-over-period, seasonality, trends |
| Statistical | Distribution, outliers, drift |

### Cross-Layer (7 Rules)
- End-to-end lineage
- Data latency compliance
- Historical consistency

> Full rule catalog: [data_validation_rules.md](file:///Users/gugha/data_validation/data_validation_rules.md)

---

## 🔌 MCP Integration Architecture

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
│   (Google)   │ │ for Databases│ │              │ │              │ │              │
├──────────────┤ ├──────────────┤ ├──────────────┤ ├──────────────┤ ├──────────────┤
│ • Query data │ │ • AlloyDB    │ │ • Alerts     │ │ • Issues     │ │ • Logging    │
│ • Schema     │ │ • Spanner    │ │ • Reports    │ │ • PR review  │ │ • Metrics    │
│ • Partition  │ │ • Cloud SQL  │ │ • Channels   │ │ • Configs    │ │ • Alerts     │
│ • Dry run    │ │ • Bigtable   │ │              │ │              │ │              │
└──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘
        │               │               │               │               │
        ▼               ▼               ▼               ▼               ▼
    BigQuery      Source DBs         Slack          GitHub        Cloud Ops
```

---

## 📁 Project Structure

```
data_validation/
├── agents/
│   ├── orchestrator.py         # Main coordinator (Gemini 3 Pro)
│   ├── anomaly_agent.py        # Statistical analysis (Gemini 3 Deep Think)
│   └── remediation_agent.py    # Root cause & fixes (Gemini 3 Pro)
│
├── skills/
│   ├── cost_estimation.py      # Budget validation
│   ├── partition_validation.py # Partition checks
│   ├── schema_validation.py    # Schema drift
│   ├── quality_check.py        # SQL rule execution
│   ├── reconciliation.py       # Cross-layer comparison
│   └── reporting.py            # Report generation
│
├── mcp/
│   ├── bigquery_client.py      # BigQuery MCP client wrapper
│   ├── slack_client.py         # Slack MCP client wrapper
│   └── toolbox_client.py       # MCP Toolbox client wrapper
│
├── config/
│   ├── rules/
│   │   ├── bronze_rules.yaml
│   │   ├── silver_rules.yaml
│   │   └── gold_rules.yaml
│   ├── budgets.yaml            # Cost thresholds
│   └── alert_config.yaml       # Notification settings
│
├── integrations/
│   ├── dbt_hooks.py            # dbt pre/post hooks
│   ├── dataform_assertions.py  # Dataform integration
│   └── composer_operators.py   # Airflow operators
│
└── deploy/
    ├── terraform/              # Infrastructure
    └── cloudbuild.yaml         # CI/CD
```

---

## 💰 Cost & Performance

| Metric | Old (9 Agents) | New (3 Agents + Skills + MCP) |
|--------|----------------|-------------------------------|
| LLM Calls per Run | 9 | 1-3 |
| Latency | 15-30s | 5-10s |
| Cost per Run | ~$0.10-0.50 | ~$0.02-0.10 |
| Maintenance | High (custom tools) | Low (MCP standard) |

---

## 🔄 Integration Patterns

### dbt/Dataform
- Pre-hook: Run left-shift validation (cost, partition, schema)
- Post-hook: Run quality validation

### Cloud Composer / Airflow
- Custom operator wrapping orchestrator agent
- Left-shift gate before load tasks

### CI/CD (Pull Request)
- Validate SQL changes in PRs
- Block merges if validation fails
- Comment results on PR

---

## 🚀 Implementation Phases

| Phase | Duration | Deliverables |
|-------|----------|--------------|
| **1. Foundation** | Week 1-2 | BigQuery MCP setup, Orchestrator skeleton, Skills framework |
| **2. Left-Shift** | Week 3-4 | Cost + Partition + Schema skills, Gate logic |
| **3. Quality** | Week 5-6 | Quality + Reconciliation skills, Rule engine |
| **4. Advanced** | Week 7-8 | Anomaly + Remediation agents, Slack/GitHub MCP |
| **5. Integration** | Week 9-10 | dbt hooks, Airflow operators, CI/CD pipeline |

---

## 🔐 Security

| Concern | Solution |
|---------|----------|
| Cost control | Budget gates block expensive queries |
| Data access | Workload Identity, VPC Service Controls |
| Authentication | OAuth2/OIDC via MCP |
| Audit | All actions logged to Cloud Logging |
| Least privilege | Per-agent IAM roles |

---

## ⚙️ Execution Modes

The framework supports multiple execution modes to balance latency and scalability.

| Mode | Orchestrator Location | Use Case | Latency |
|------|----------------------|----------|---------|
| **Local** | Python SDK on developer machine | Development, debugging | <2s |
| **Hybrid** | Local orchestrator → Remote agents | Development with full capabilities | 2-5s |
| **Remote** | Vertex AI Agent Engine | Production, CI/CD | 5-15s |

**Mode selection**: Set via environment variable or config:
```yaml
execution:
  mode: local  # local | hybrid | remote
  agent_engine_endpoint: projects/xxx/locations/us-central1/agents/yyy
```

**Cold start mitigation** (Remote mode):
- Use Agent Engine "keep-warm" scheduling for production workloads
- Pre-warm agents via Cloud Scheduler ping every 5 minutes
- For CI/CD, accept cold start latency (acceptable in batch context)

---

## 🔒 Remediation Workflow (Human-in-the-Loop)

The Remediation Agent **proposes** fixes but does **NOT** auto-apply them.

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
                         │ • Root cause│           │ Execute DDL │
                         │ • Fix SQL   │           │ or DML only │
                         │ • Impact    │           │ after human │
                         │   analysis  │           │ confirmation│
                         └─────────────┘           └─────────────┘
```

**Proposal states**:
| State | Description |
|-------|-------------|
| `PENDING` | Awaiting human review |
| `APPROVED` | Human approved, ready to execute |
| `REJECTED` | Human rejected, archived |
| `APPLIED` | Successfully executed |
| `FAILED` | Execution failed |

**Approval channels**:
- CLI: Interactive prompt before apply
- Slack: Approval button in notification
- GitHub: PR approval for schema changes
- JIRA: Ticket workflow transition

> [!CAUTION]
> The Remediation Agent can ONLY generate fix proposals. Actual execution requires explicit human approval. This prevents accidental data corruption.

---

## 📡 MCP Transport Recommendation

For CLI integration, use **stdio transport** over HTTP for optimal performance.

| Transport | Latency | Use Case |
|-----------|---------|----------|
| **stdio** | <10ms | Local CLI (recommended) |
| **HTTP** | 50-200ms | Remote/containerized agents |
| **SSE** | Variable | Streaming results |

**CLI configuration** (OpenCode fork):
```yaml
mcp_servers:
  dv-agent:
    transport: stdio
    command: "dv-agent serve --mode local"
```

**Why stdio for CLI**:
- No port management overhead
- Lower serialization latency
- Direct process communication
- Better error handling (exit codes)

---

## 📚 Related Documents

| Document | Description |
|----------|-------------|
| [data_validation_rules.md](file:///Users/gugha/data_validation/data_validation_rules.md) | Complete rule catalog (120+ rules) |
| [agent_vs_skills_analysis.md](file:///Users/gugha/data_validation/agent_vs_skills_analysis.md) | Detailed agent/skill decision rationale |
| [mcp_integration_analysis.md](file:///Users/gugha/data_validation/mcp_integration_analysis.md) | MCP server capabilities and mapping |
