# Agent vs Skills Analysis: Optimized Architecture

This document analyzes which proposed sub-agents can be replaced with **skills (tools)** for a more efficient, cost-effective design.

---

## 🎯 Decision Framework

| Criteria | Use **Agent** | Use **Skill (Tool)** |
|----------|---------------|----------------------|
| **Reasoning required** | Complex decisions, multi-step logic | Deterministic, procedural |
| **Input variability** | Unstructured, natural language | Structured, predictable |
| **Output generation** | Dynamic, contextual | Fixed format |
| **Error handling** | Needs judgment to recover | Can fail with clear error codes |
| **Cost sensitivity** | Acceptable latency/cost | High volume, needs efficiency |
| **State management** | Maintains conversation context | Stateless execution |

---

## 📊 Sub-Agent Analysis

### ✅ KEEP AS AGENT

| Component | Reasoning | Model |
|-----------|-----------|-------|
| **Orchestrator Agent** | Complex workflow coordination, multi-step decisions, handles ambiguity | Gemini 3 Pro |
| **Anomaly Detection Agent** | Requires statistical reasoning, pattern interpretation, judgment calls | Gemini 3 Deep Think |
| **Remediation Agent** | Root cause analysis, contextual fix generation, requires creativity | Gemini 3 Pro |

---

### ⚡ CONVERT TO SKILL (TOOL)

| Component | Why Convert? | Implementation |
|-----------|--------------|----------------|
| **Cost Estimator** | Deterministic: dry run → calculate → compare threshold | Python function |
| **Partition Validator** | Deterministic: query INFORMATION_SCHEMA → evaluate rules | Python function |
| **Schema Agent** | Deterministic: fetch schemas → diff → report | Python function |
| **Quality Agent** | Mostly SQL execution → threshold comparison | SQL + Python |
| **Reconciliation Agent** | Count comparison, simple arithmetic | Python function |
| **Reporting Agent** | Template-based report generation | Python + Jinja |

---

## 🔄 Optimized Architecture

### Before: 9 Agents
```
ORCHESTRATOR ─┬─ Cost Estimator Agent
              ├─ Partition Validator Agent
              ├─ Schema Agent
              ├─ Quality Agent
              ├─ Reconciliation Agent
              ├─ Anomaly Agent
              ├─ Remediation Agent
              └─ Reporting Agent
```

### After: 3 Agents + 6 Skills
```
                    ┌──────────────────────────────────────────────┐
                    │           ORCHESTRATOR AGENT                  │
                    │           (Gemini 3 Pro)                      │
                    │                                               │
                    │  Skills:                                      │
                    │  • cost_estimation_skill                      │
                    │  • partition_validation_skill                 │
                    │  • schema_validation_skill                    │
                    │  • quality_check_skill                        │
                    │  • reconciliation_skill                       │
                    │  • reporting_skill                            │
                    └───────────────┬───────────────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
            ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
            │   ANOMALY   │ │ REMEDIATION │ │ HUMAN       │
            │   AGENT     │ │   AGENT     │ │ ESCALATION  │
            │             │ │             │ │             │
            │ Deep Think  │ │ Gemini 3    │ │ (Optional)  │
            └─────────────┘ └─────────────┘ └─────────────┘
```

---

## 📝 Skill Definitions

### 1. Cost Estimation Skill

```python
# tools/cost_estimation_skill.py

def cost_estimation_skill(
    query: str,
    project: str,
    budget_usd: float = 10.0
) -> dict:
    """
    Estimates BigQuery query cost using dry run.
    
    Returns:
        {
            "bytes_processed": int,
            "estimated_cost_usd": float,
            "within_budget": bool,
            "recommendation": "APPROVE" | "WARN" | "REJECT",
            "optimizations": [str]
        }
    """
    from google.cloud import bigquery
    
    client = bigquery.Client(project=project)
    job_config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
    query_job = client.query(query, job_config=job_config)
    
    bytes_processed = query_job.total_bytes_processed
    cost_per_tib = 6.25
    estimated_cost = (bytes_processed / (1024**4)) * cost_per_tib
    
    # Detect optimization opportunities
    optimizations = []
    if "SELECT *" in query.upper():
        optimizations.append("Avoid SELECT * - specify columns explicitly")
    if not any(kw in query.upper() for kw in ["WHERE", "PARTITION"]):
        optimizations.append("Add WHERE clause to enable partition pruning")
    
    # Decision logic
    if estimated_cost > budget_usd:
        recommendation = "REJECT"
    elif estimated_cost > budget_usd * 0.8:
        recommendation = "WARN"
    else:
        recommendation = "APPROVE"
    
    return {
        "bytes_processed": bytes_processed,
        "bytes_processed_gb": round(bytes_processed / (1024**3), 2),
        "estimated_cost_usd": round(estimated_cost, 4),
        "budget_usd": budget_usd,
        "within_budget": estimated_cost <= budget_usd,
        "recommendation": recommendation,
        "optimizations": optimizations
    }
```

---

### 2. Partition Validation Skill

```python
# tools/partition_validation_skill.py

def partition_validation_skill(
    project: str,
    dataset: str,
    table: str,
    query: str = None
) -> dict:
    """
    Validates partition configuration and usage.
    
    Returns:
        {
            "is_partitioned": bool,
            "partition_column": str,
            "partition_count": int,
            "hot_partitions": list,
            "empty_partitions": list,
            "pruning_effective": bool,
            "issues": [str],
            "recommendation": "PASS" | "WARN" | "FAIL"
        }
    """
    from google.cloud import bigquery
    
    client = bigquery.Client(project=project)
    issues = []
    
    # Check partition configuration
    config_query = f"""
    SELECT column_name, data_type
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}' AND is_partitioning_column = 'YES'
    """
    config_result = list(client.query(config_query).result())
    
    if not config_result:
        return {
            "is_partitioned": False,
            "issues": ["Table is not partitioned - consider adding partition"],
            "recommendation": "WARN"
        }
    
    partition_column = config_result[0]["column_name"]
    partition_type = config_result[0]["data_type"]
    
    # Get partition stats
    stats_query = f"""
    SELECT 
        partition_id,
        total_rows,
        total_logical_bytes
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.PARTITIONS`
    WHERE table_name = '{table}'
    ORDER BY partition_id
    """
    partitions = list(client.query(stats_query).result())
    
    # Analyze partitions
    total_bytes = sum(p["total_logical_bytes"] or 0 for p in partitions)
    avg_bytes = total_bytes / len(partitions) if partitions else 0
    
    hot_partitions = [
        p["partition_id"] for p in partitions
        if (p["total_logical_bytes"] or 0) > avg_bytes * 10
    ]
    empty_partitions = [
        p["partition_id"] for p in partitions
        if (p["total_rows"] or 0) == 0
    ]
    
    if hot_partitions:
        issues.append(f"Hot partitions detected: {hot_partitions}")
    if len(empty_partitions) > 10:
        issues.append(f"{len(empty_partitions)} empty partitions - consider cleanup")
    if len(partitions) > 3500:
        issues.append(f"Approaching partition limit: {len(partitions)}/4000")
    
    # Check pruning if query provided
    pruning_effective = True
    if query and partition_column.lower() not in query.lower():
        pruning_effective = False
        issues.append(f"Query does not filter on partition column: {partition_column}")
    
    # Determine recommendation
    if not pruning_effective or hot_partitions:
        recommendation = "WARN"
    elif len(partitions) > 3500:
        recommendation = "FAIL"
    else:
        recommendation = "PASS"
    
    return {
        "is_partitioned": True,
        "partition_column": partition_column,
        "partition_type": partition_type,
        "partition_count": len(partitions),
        "average_partition_gb": round(avg_bytes / (1024**3), 2),
        "hot_partitions": hot_partitions,
        "empty_partitions": empty_partitions[:10],  # First 10
        "pruning_effective": pruning_effective,
        "issues": issues,
        "recommendation": recommendation
    }
```

---

### 3. Schema Validation Skill

```python
# tools/schema_validation_skill.py

def schema_validation_skill(
    project: str,
    dataset: str,
    table: str,
    expected_schema: dict
) -> dict:
    """
    Compares actual schema against expected schema.
    
    Returns:
        {
            "matches": bool,
            "new_columns": list,
            "missing_columns": list,
            "type_changes": list,
            "recommendation": "PASS" | "WARN" | "FAIL"
        }
    """
    from google.cloud import bigquery
    
    client = bigquery.Client(project=project)
    
    query = f"""
    SELECT column_name, data_type, is_nullable
    FROM `{project}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
    WHERE table_name = '{table}'
    ORDER BY ordinal_position
    """
    actual_cols = {
        row["column_name"]: {
            "type": row["data_type"],
            "nullable": row["is_nullable"]
        }
        for row in client.query(query).result()
    }
    
    expected_cols = expected_schema.get("columns", {})
    
    new_columns = [c for c in actual_cols if c not in expected_cols]
    missing_columns = [c for c in expected_cols if c not in actual_cols]
    
    type_changes = []
    for col in actual_cols:
        if col in expected_cols:
            if actual_cols[col]["type"] != expected_cols[col].get("type"):
                type_changes.append({
                    "column": col,
                    "expected": expected_cols[col].get("type"),
                    "actual": actual_cols[col]["type"]
                })
    
    # Determine recommendation
    if type_changes or missing_columns:
        recommendation = "FAIL"
    elif new_columns:
        recommendation = "WARN"
    else:
        recommendation = "PASS"
    
    return {
        "matches": not (new_columns or missing_columns or type_changes),
        "new_columns": new_columns,
        "missing_columns": missing_columns,
        "type_changes": type_changes,
        "actual_column_count": len(actual_cols),
        "expected_column_count": len(expected_cols),
        "recommendation": recommendation
    }
```

---

### 4. Quality Check Skill

```python
# tools/quality_check_skill.py

def quality_check_skill(
    project: str,
    dataset: str,
    table: str,
    rules: list[dict]
) -> dict:
    """
    Executes data quality rules against a table.
    
    Rules format:
    [
        {"rule_id": "CMP-001", "type": "null_check", "column": "id"},
        {"rule_id": "UNQ-001", "type": "uniqueness", "columns": ["id"]},
        {"rule_id": "RNG-001", "type": "range", "column": "age", "min": 0, "max": 150}
    ]
    """
    from google.cloud import bigquery
    
    client = bigquery.Client(project=project)
    full_table = f"`{project}.{dataset}.{table}`"
    
    results = []
    
    for rule in rules:
        rule_id = rule["rule_id"]
        rule_type = rule["type"]
        
        if rule_type == "null_check":
            col = rule["column"]
            query = f"""
            SELECT 
                COUNT(*) as total,
                COUNTIF({col} IS NULL) as nulls
            FROM {full_table}
            """
            row = list(client.query(query).result())[0]
            null_pct = (row["nulls"] / row["total"] * 100) if row["total"] > 0 else 0
            passed = null_pct == 0
            results.append({
                "rule_id": rule_id,
                "passed": passed,
                "details": f"Null count: {row['nulls']} ({null_pct:.2f}%)"
            })
            
        elif rule_type == "uniqueness":
            cols = ", ".join(rule["columns"])
            query = f"""
            SELECT COUNT(*) as total, COUNT(DISTINCT {cols}) as distinct_count
            FROM {full_table}
            """
            row = list(client.query(query).result())[0]
            passed = row["total"] == row["distinct_count"]
            results.append({
                "rule_id": rule_id,
                "passed": passed,
                "details": f"Total: {row['total']}, Distinct: {row['distinct_count']}"
            })
            
        elif rule_type == "range":
            col = rule["column"]
            min_val = rule.get("min")
            max_val = rule.get("max")
            conditions = []
            if min_val is not None:
                conditions.append(f"{col} < {min_val}")
            if max_val is not None:
                conditions.append(f"{col} > {max_val}")
            where_clause = " OR ".join(conditions)
            query = f"""
            SELECT COUNT(*) as violations
            FROM {full_table}
            WHERE {where_clause}
            """
            row = list(client.query(query).result())[0]
            passed = row["violations"] == 0
            results.append({
                "rule_id": rule_id,
                "passed": passed,
                "details": f"Out of range violations: {row['violations']}"
            })
    
    passed_count = sum(1 for r in results if r["passed"])
    
    return {
        "total_rules": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "pass_rate": round(passed_count / len(results) * 100, 1) if results else 100,
        "results": results,
        "recommendation": "PASS" if passed_count == len(results) else "FAIL"
    }
```

---

### 5. Reconciliation Skill

```python
# tools/reconciliation_skill.py

def reconciliation_skill(
    project: str,
    source_table: str,  # "dataset.table"
    target_table: str,  # "dataset.table"
    group_by: list[str] = None,
    metrics: list[str] = ["count"]
) -> dict:
    """
    Reconciles row counts and aggregates between tables.
    """
    from google.cloud import bigquery
    
    client = bigquery.Client(project=project)
    
    results = {}
    
    for metric in metrics:
        if metric == "count":
            source_query = f"SELECT COUNT(*) as val FROM `{project}.{source_table}`"
            target_query = f"SELECT COUNT(*) as val FROM `{project}.{target_table}`"
            
            source_val = list(client.query(source_query).result())[0]["val"]
            target_val = list(client.query(target_query).result())[0]["val"]
            
            diff = target_val - source_val
            diff_pct = (diff / source_val * 100) if source_val > 0 else 0
            
            results["row_count"] = {
                "source": source_val,
                "target": target_val,
                "difference": diff,
                "difference_pct": round(diff_pct, 2),
                "matched": diff == 0
            }
    
    all_matched = all(r.get("matched", False) for r in results.values())
    
    return {
        "source_table": source_table,
        "target_table": target_table,
        "metrics": results,
        "all_matched": all_matched,
        "recommendation": "PASS" if all_matched else "FAIL"
    }
```

---

### 6. Reporting Skill

```python
# tools/reporting_skill.py

def reporting_skill(
    validation_results: dict,
    format: str = "markdown"
) -> dict:
    """
    Generates validation report from results.
    """
    import json
    from datetime import datetime
    
    run_id = validation_results.get("run_id", "unknown")
    table = validation_results.get("table", "unknown")
    
    passed = validation_results.get("passed", 0)
    failed = validation_results.get("failed", 0)
    total = passed + failed
    
    if format == "markdown":
        report = f"""
# Validation Report

**Run ID:** {run_id}  
**Table:** {table}  
**Timestamp:** {datetime.now().isoformat()}

## Summary
| Metric | Value |
|--------|-------|
| Total Rules | {total} |
| Passed | {passed} ✅ |
| Failed | {failed} ❌ |
| Pass Rate | {round(passed/total*100, 1) if total > 0 else 0}% |

## Details
"""
        for result in validation_results.get("results", []):
            status = "✅" if result["passed"] else "❌"
            report += f"- {status} **{result['rule_id']}**: {result['details']}\n"
        
        return {"format": "markdown", "content": report}
    
    elif format == "json":
        return {"format": "json", "content": json.dumps(validation_results, indent=2)}
    
    elif format == "slack":
        color = "good" if failed == 0 else "danger"
        return {
            "format": "slack",
            "content": {
                "attachments": [{
                    "color": color,
                    "title": f"Validation: {table}",
                    "text": f"Passed: {passed}/{total}",
                    "fields": [
                        {"title": "Run ID", "value": run_id, "short": True},
                        {"title": "Status", "value": "PASS" if failed == 0 else "FAIL", "short": True}
                    ]
                }]
            }
        }
```

---

## 🔧 Registering Skills with Orchestrator Agent

```python
# agents/orchestrator.py

from vertexai.preview import reasoning_engines
from tools.cost_estimation_skill import cost_estimation_skill
from tools.partition_validation_skill import partition_validation_skill
from tools.schema_validation_skill import schema_validation_skill
from tools.quality_check_skill import quality_check_skill
from tools.reconciliation_skill import reconciliation_skill
from tools.reporting_skill import reporting_skill

# Define tools for the orchestrator
ORCHESTRATOR_TOOLS = [
    cost_estimation_skill,
    partition_validation_skill,
    schema_validation_skill,
    quality_check_skill,
    reconciliation_skill,
    reporting_skill,
    # Agent delegation tools (for calling sub-agents)
    "delegate_to_anomaly_agent",
    "delegate_to_remediation_agent",
]

orchestrator_agent = reasoning_engines.LangchainAgent(
    model="gemini-3.0-pro",
    tools=ORCHESTRATOR_TOOLS,
    system_instruction="""
    You are the Data Validation Orchestrator. You coordinate validation workflows.
    
    For DETERMINISTIC checks, use your built-in skills directly:
    - cost_estimation_skill: Estimate query costs
    - partition_validation_skill: Validate partition configuration
    - schema_validation_skill: Compare schemas
    - quality_check_skill: Run data quality rules
    - reconciliation_skill: Compare row counts
    - reporting_skill: Generate reports
    
    For tasks requiring REASONING, delegate to specialized agents:
    - Anomaly detection: Patterns, trends, statistical analysis
    - Remediation: Root cause analysis, fix suggestions
    
    Always run left-shift validations (cost, partition, schema) BEFORE data loads.
    """
)
```

---

## 💰 Cost & Performance Comparison

| Metric | 9 Agents | 3 Agents + 6 Skills |
|--------|----------|---------------------|
| **LLM API Calls** | 9 per validation | 1-3 per validation |
| **Latency** | ~15-30 seconds | ~5-10 seconds |
| **Cost per run** | ~$0.10-0.50 | ~$0.02-0.10 |
| **Complexity** | High (9 models) | Low (3 models) |
| **Reliability** | More failure points | Fewer failure points |
| **Testability** | Harder (LLM outputs) | Easier (deterministic) |

> [!TIP]
> Skills are **~80% cheaper** and **3x faster** than equivalent agent calls for deterministic tasks.

---

## ✅ Recommendation Summary

| Component | Type | Rationale |
|-----------|------|-----------|
| Orchestrator | **Agent** | Needs reasoning for workflow decisions |
| Cost Estimator | **Skill** | Deterministic: API call → math → compare |
| Partition Validator | **Skill** | Deterministic: SQL → analyze → rules |
| Schema Validator | **Skill** | Deterministic: diff two schemas |
| Quality Checker | **Skill** | Deterministic: run SQL rules |
| Reconciliation | **Skill** | Deterministic: compare counts |
| Anomaly Detection | **Agent** | Requires statistical reasoning |
| Remediation | **Agent** | Requires creative problem-solving |
| Reporting | **Skill** | Deterministic: template generation |

---

## 🔄 When to Promote Skill → Agent

A skill should be promoted to an agent if:
1. Rules become too complex to encode deterministically
2. Natural language interpretation is needed
3. Context from multiple sources must be synthesized
4. The output format is highly variable
5. Human-like judgment is required

For example, a simple reconciliation skill might become an agent if:
- It needs to explain *why* counts differ
- It must search for related discrepancies
- It should suggest investigation steps
