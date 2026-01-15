# Data Validation Rules for Medallion Architecture in BigQuery

A comprehensive reference for building an AI agent-based data validation framework on Vertex AI.

---

## Architecture Overview

| Layer | Purpose | Data State |
|-------|---------|------------|
| **Bronze** | Raw ingestion | Exact copy of source data, minimal transformation |
| **Silver** | Cleaned & conformed | Deduplicated, validated, standardized |
| **Gold** | Business-ready | Aggregated, enriched, optimized for analytics |

---

## 🥉 Bronze Layer Validation Rules

The Bronze layer contains raw data as-is from source systems. Validation focuses on **ingestion integrity** and **source fidelity**.

### 1. Schema Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| BRZ-SCH-001 | Schema Drift Detection | Detect new, removed, or modified columns compared to expected schema | Critical |
| BRZ-SCH-002 | Data Type Consistency | Verify column data types match expected source schema | Critical |
| BRZ-SCH-003 | Column Order Preservation | Ensure column order matches source (if order-dependent) | Warning |
| BRZ-SCH-004 | Nested Structure Validation | Validate STRUCT/ARRAY field structures are intact | High |

### 2. Ingestion Completeness
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| BRZ-ING-001 | Row Count Reconciliation | Compare ingested row count vs source row count | Critical |
| BRZ-ING-002 | File/Partition Completeness | Verify all expected files/partitions were loaded | Critical |
| BRZ-ING-003 | Byte Size Validation | Compare data size against expected thresholds | Warning |
| BRZ-ING-004 | Null Row Detection | Identify completely null/empty rows | High |
| BRZ-ING-005 | Ingestion Timestamp Presence | Ensure metadata columns (_ingestion_time, _source_file) are populated | High |

### 3. Data Freshness
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| BRZ-FRS-001 | Staleness Check | Data should not be older than SLA threshold | Critical |
| BRZ-FRS-002 | Expected Arrival Time | Data should arrive within expected window | High |
| BRZ-FRS-003 | Incremental Load Gaps | Detect missing time intervals in incremental loads | Critical |
| BRZ-FRS-004 | Duplicate Batch Detection | Identify if same batch was loaded multiple times | High |

### 4. Source Fidelity
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| BRZ-SRC-001 | Checksum Validation | Verify file/record checksums match source | Critical |
| BRZ-SRC-002 | Encoding Validation | Ensure character encoding is preserved (UTF-8, etc.) | High |
| BRZ-SRC-003 | Special Character Preservation | Verify special characters weren't corrupted | Medium |
| BRZ-SRC-004 | Truncation Detection | Detect if string fields were truncated during load | High |

### 5. Metadata Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| BRZ-META-001 | Source System Identifier | Validate source_system column is populated | High |
| BRZ-META-002 | Load Timestamp Accuracy | Ensure load_timestamp is within expected range | Medium |
| BRZ-META-003 | File Name Pattern | Source file names match expected pattern | Medium |
| BRZ-META-004 | Batch ID Uniqueness | Each batch has a unique identifier | High |

---

## 🥈 Silver Layer Validation Rules

The Silver layer contains cleansed, deduplicated, and conformed data. Validation focuses on **data quality**, **business rules**, and **referential integrity**.

### 1. Data Completeness
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-CMP-001 | Required Field Non-Null | Critical fields must not be null | Critical |
| SLV-CMP-002 | Conditional Nullability | Fields null only when specific conditions are met | High |
| SLV-CMP-003 | Completeness Percentage | Column should have >= X% non-null values | High |
| SLV-CMP-004 | Cross-Field Completeness | If field A is populated, field B must also be populated | High |
| SLV-CMP-005 | Record Completeness Score | Calculate and threshold overall record completeness | Medium |

### 2. Data Uniqueness
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-UNQ-001 | Primary Key Uniqueness | Primary key columns must be unique | Critical |
| SLV-UNQ-002 | Composite Key Uniqueness | Combination of columns must be unique | Critical |
| SLV-UNQ-003 | Natural Key Uniqueness | Business/natural keys should be unique | High |
| SLV-UNQ-004 | Duplicate Detection | Identify semantic duplicates based on business rules | High |
| SLV-UNQ-005 | Near-Duplicate Detection | Fuzzy matching to find potential duplicates | Medium |

### 3. Referential Integrity
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-REF-001 | Foreign Key Validity | FK values must exist in parent table | Critical |
| SLV-REF-002 | Orphan Record Detection | Child records without parent must be flagged | High |
| SLV-REF-003 | Cross-Table Consistency | Related records across tables must be consistent | High |
| SLV-REF-004 | Lookup Value Validation | Values must exist in reference/lookup tables | Critical |
| SLV-REF-005 | Hierarchical Integrity | Parent-child hierarchies must be valid (no cycles) | High |

### 4. Data Type & Format Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-FMT-001 | Date Format Validation | Dates must be valid and in expected format | Critical |
| SLV-FMT-002 | Timestamp Consistency | Timestamps in consistent timezone (UTC preferred) | High |
| SLV-FMT-003 | Numeric Precision | Numbers within expected precision/scale | High |
| SLV-FMT-004 | Email Format | Email fields match valid email pattern | Medium |
| SLV-FMT-005 | Phone Number Format | Phone numbers in standardized format | Medium |
| SLV-FMT-006 | URL Format Validation | URLs are syntactically valid | Medium |
| SLV-FMT-007 | Boolean Standardization | Boolean values normalized (true/false, not 1/0/yes/no mix) | High |
| SLV-FMT-008 | Currency Code Validation | Currency codes match ISO 4217 | High |
| SLV-FMT-009 | Country Code Validation | Country codes match ISO 3166 | High |
| SLV-FMT-010 | UUID Format Validation | UUIDs match standard format | Medium |

### 5. Range & Boundary Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-RNG-001 | Numeric Range Check | Values within min/max boundaries | High |
| SLV-RNG-002 | Date Range Check | Dates within valid range (not future, not too old) | High |
| SLV-RNG-003 | Percentage Bounds | Percentage fields between 0-100 | High |
| SLV-RNG-004 | Age Validation | Age values within reasonable bounds | Medium |
| SLV-RNG-005 | Negative Value Check | Fields that should be positive contain no negatives | High |
| SLV-RNG-006 | Zero Value Check | Fields that should be non-zero are validated | Medium |
| SLV-RNG-007 | String Length Validation | Strings within expected length bounds | Medium |

### 6. Pattern & Domain Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-PAT-001 | Regex Pattern Match | Values match expected regex pattern | High |
| SLV-PAT-002 | Enumeration Validation | Values belong to allowed set of values | Critical |
| SLV-PAT-003 | Category Validation | Category fields contain valid categories | High |
| SLV-PAT-004 | Status Code Validation | Status codes are from valid set | High |
| SLV-PAT-005 | Code Format Validation | Business codes match expected format (SKU, etc.) | High |

### 7. Consistency & Cross-Field Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-CON-001 | Start/End Date Logic | Start date must be before end date | Critical |
| SLV-CON-002 | Calculated Field Validation | Derived fields match expected calculation | High |
| SLV-CON-003 | Cross-Field Dependency | If A = X, then B must = Y | High |
| SLV-CON-004 | Sum Validation | Detail records sum to expected total | Critical |
| SLV-CON-005 | Mutual Exclusivity | Mutually exclusive fields validation | High |
| SLV-CON-006 | Address Component Consistency | City, State, Zip should be geographically consistent | Medium |
| SLV-CON-007 | Currency Amount Consistency | Amounts and currency codes are consistent | High |

### 8. Temporal Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-TMP-001 | Temporal Ordering | Event sequence follows logical order | High |
| SLV-TMP-002 | SCD2 Validity | Slowly changing dimension dates don't overlap | Critical |
| SLV-TMP-003 | Effective Date Logic | Effective dates are logically valid | High |
| SLV-TMP-004 | No Future Dates | Transaction dates should not be in future | High |
| SLV-TMP-005 | Timestamp Reasonableness | Timestamps within reasonable business hours | Low |

### 9. Deduplication Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-DDP-001 | Exact Duplicate Removal | No exact duplicate records exist | Critical |
| SLV-DDP-002 | Merge Rule Validation | Merged records follow business merge rules | High |
| SLV-DDP-003 | Survivorship Validation | Correct record selected as survivor | High |

### 10. Data Transformation Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| SLV-TRN-001 | Row Count Preservation | Row count delta is within expected range | Critical |
| SLV-TRN-002 | Value Mapping Validation | Mapped values are correctly transformed | High |
| SLV-TRN-003 | Aggregation Accuracy | Aggregated values match source granular data | Critical |
| SLV-TRN-004 | Filter Logic Validation | Filtered records meet filter criteria | High |

---

## 🥇 Gold Layer Validation Rules

The Gold layer contains business-ready, aggregated, and enriched data. Validation focuses on **business logic**, **analytical correctness**, and **consumption readiness**.

### 1. Business Rule Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-BUS-001 | KPI Calculation Accuracy | KPIs calculated correctly per business definitions | Critical |
| GLD-BUS-002 | Business Threshold Compliance | Values within expected business thresholds | High |
| GLD-BUS-003 | Business Exception Detection | Flag records violating business rules | High |
| GLD-BUS-004 | Segment Classification | Records correctly classified into segments | High |
| GLD-BUS-005 | Pricing Rule Compliance | Prices follow business pricing rules | Critical |
| GLD-BUS-006 | Discount Validation | Discounts within allowed ranges | High |
| GLD-BUS-007 | Tax Calculation Validation | Tax amounts calculated correctly | Critical |

### 2. Aggregation Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-AGG-001 | Sum/Total Reconciliation | Aggregated totals match Silver layer granular data | Critical |
| GLD-AGG-002 | Count Accuracy | Record counts match expected aggregation | Critical |
| GLD-AGG-003 | Average/Mean Validation | Calculated averages are mathematically correct | High |
| GLD-AGG-004 | Min/Max Validation | Min/Max values are accurate | High |
| GLD-AGG-005 | Distinct Count Validation | Distinct counts are accurate | High |
| GLD-AGG-006 | Weighted Average Validation | Weighted calculations are correct | High |
| GLD-AGG-007 | Percentage Distribution | Percentages sum to 100% where expected | High |
| GLD-AGG-008 | Running Total Validation | Cumulative/running totals are accurate | High |

### 3. Dimensional Integrity
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-DIM-001 | Dimension Coverage | All facts have valid dimension references | Critical |
| GLD-DIM-002 | Dimension Hierarchy Validity | Hierarchies roll up correctly | Critical |
| GLD-DIM-003 | Conformed Dimension Consistency | Conformed dimensions match across fact tables | Critical |
| GLD-DIM-004 | Junk Dimension Validity | Junk dimension combinations are valid | Medium |
| GLD-DIM-005 | Date Dimension Coverage | All dates in facts exist in date dimension | Critical |
| GLD-DIM-006 | Slowly Changing Dimension Accuracy | SCD attributes tracked correctly | High |

### 4. Fact Table Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-FCT-001 | Measure Reasonableness | Fact measures within expected ranges | High |
| GLD-FCT-002 | Grain Consistency | Each row represents expected grain | Critical |
| GLD-FCT-003 | Additive Measure Validation | Additive measures aggregate correctly | Critical |
| GLD-FCT-004 | Semi-Additive Measure Validation | Semi-additive measures handled correctly | High |
| GLD-FCT-005 | Non-Additive Measure Validation | Non-additive measures (ratios) calculated correctly | High |
| GLD-FCT-006 | Factless Fact Validation | Events/coverage facts properly captured | Medium |

### 5. Time-Series Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-TIM-001 | Period-Over-Period Reasonableness | Values don't change unreasonably vs prior period | High |
| GLD-TIM-002 | Seasonality Validation | Values align with expected seasonal patterns | Medium |
| GLD-TIM-003 | Trend Anomaly Detection | Detect unexpected trend breaks | High |
| GLD-TIM-004 | YTD/MTD/QTD Accuracy | Period-to-date calculations are correct | Critical |
| GLD-TIM-005 | Rolling Average Validation | Rolling calculations are accurate | High |
| GLD-TIM-006 | Gap Detection | No unexpected gaps in time series | High |

### 6. Cross-Layer Reconciliation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-REC-001 | Bronze-to-Gold Row Lineage | Row counts reconcile across layers | Critical |
| GLD-REC-002 | Silver-to-Gold Metric Reconciliation | Metrics match between Silver and Gold | Critical |
| GLD-REC-003 | Source System Reconciliation | Totals match source system reports | Critical |
| GLD-REC-004 | Cross-Domain Reconciliation | Related domains produce consistent totals | High |
| GLD-REC-005 | Historical Consistency | Historical data hasn't unexpectedly changed | Critical |

### 7. Data Enrichment Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-ENR-001 | Enrichment Completeness | Enriched fields populated where expected | High |
| GLD-ENR-002 | Geocoding Accuracy | Geocoded data matches address | Medium |
| GLD-ENR-003 | External Data Freshness | Enrichment data is current | High |
| GLD-ENR-004 | Derived Attribute Accuracy | Derived/calculated attributes are correct | High |
| GLD-ENR-005 | Scoring Model Validation | ML-derived scores within expected distribution | High |

### 8. Consumption Readiness
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-CON-001 | Dashboard Metric Accuracy | Metrics match dashboard requirements | Critical |
| GLD-CON-002 | Report Totals Validation | Totals match expected report outputs | Critical |
| GLD-CON-003 | API Response Validation | Data meets API contract requirements | High |
| GLD-CON-004 | Export Format Compliance | Data exports in required formats | High |
| GLD-CON-005 | BI Tool Compatibility | Data optimized for BI tool consumption | Medium |

### 9. Statistical Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-STA-001 | Distribution Validation | Data distribution matches expected pattern | Medium |
| GLD-STA-002 | Outlier Detection | Statistical outliers flagged appropriately | High |
| GLD-STA-003 | Variance Threshold | Variance within acceptable limits | High |
| GLD-STA-004 | Standard Deviation Check | Values within N standard deviations | Medium |
| GLD-STA-005 | Data Drift Detection | Statistical properties haven't drifted | High |

### 10. Performance & Optimization Validation
| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| GLD-PRF-001 | Partition Pruning Efficiency | Queries utilize partition pruning | Medium |
| GLD-PRF-002 | Clustering Effectiveness | Clustering keys optimize query patterns | Medium |
| GLD-PRF-003 | Materialized View Freshness | MVs are up-to-date | High |
| GLD-PRF-004 | Table Size Reasonableness | Table sizes within expected growth | Medium |

---

## 🔄 Cross-Layer Validation Rules

These rules validate consistency and lineage across all layers.

| Rule ID | Rule Name | Description | Severity |
|---------|-----------|-------------|----------|
| XLR-001 | End-to-End Row Lineage | Track row counts through all layers | Critical |
| XLR-002 | Data Latency Compliance | Data flows through layers within SLA | Critical |
| XLR-003 | Schema Evolution Tracking | Schema changes propagate correctly | High |
| XLR-004 | Audit Trail Completeness | Full audit trail exists for all changes | High |
| XLR-005 | Dependency Chain Validation | All upstream dependencies completed | Critical |
| XLR-006 | Rollback Capability | Data can be rolled back if needed | High |
| XLR-007 | Version Consistency | Data versions are consistent across layers | High |

---

## 📊 Validation Rule Categories Summary

| Category | Bronze | Silver | Gold |
|----------|--------|--------|------|
| Schema/Structure | ✅ | ✅ | ✅ |
| Completeness | ✅ | ✅ | ✅ |
| Uniqueness | ⚪ | ✅ | ✅ |
| Referential Integrity | ⚪ | ✅ | ✅ |
| Format/Type | ⚪ | ✅ | ⚪ |
| Range/Boundary | ⚪ | ✅ | ⚪ |
| Business Rules | ⚪ | ⚪ | ✅ |
| Aggregation | ⚪ | ⚪ | ✅ |
| Cross-Layer | ✅ | ✅ | ✅ |
| Statistical | ⚪ | ⚪ | ✅ |

---

## 🏗️ Implementation Considerations for Vertex AI Agents

### Agent Design Patterns

1. **Rule Engine Agent**: Executes validation rules against BigQuery tables
2. **Anomaly Detection Agent**: Uses ML to detect data anomalies
3. **Reconciliation Agent**: Cross-layer and source reconciliation
4. **Remediation Agent**: Suggests or applies fixes for violations
5. **Reporting Agent**: Generates validation reports and alerts

### BigQuery-Specific Considerations

- Use `INFORMATION_SCHEMA` for schema validation
- Leverage `ASSERT` statements for in-pipeline validation
- Use `DATA_QUALITY` functions where available
- Consider materialized views for validation aggregations
- Use table constraints (PRIMARY KEY, FOREIGN KEY) for declarative validation

### Suggested Validation Workflow

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│   Bronze    │───▶│   Silver    │───▶│    Gold     │
│ Validation  │    │ Validation  │    │ Validation  │
└─────────────┘    └─────────────┘    └─────────────┘
       │                  │                  │
       └──────────────────┼──────────────────┘
                          ▼
                 ┌─────────────────┐
                 │  Cross-Layer    │
                 │  Reconciliation │
                 └─────────────────┘
                          │
                          ▼
                 ┌─────────────────┐
                 │   AI Agent      │
                 │   Orchestrator  │
                 └─────────────────┘
```

---

## 📝 Notes

- **Severity Levels**: Critical (blocks pipeline), High (requires immediate attention), Medium (should be addressed), Low (informational)
- Rules should be configurable with thresholds and exceptions
- All validation results should be logged for audit and trend analysis
- Consider implementing progressive validation (quick checks first, deeper checks on schedule)

---

## ⚡ Execution Order

Rules execute in phases to enable fail-fast behavior and optimize resource usage.

| Phase | Rule Categories | Rationale |
|-------|-----------------|-----------|
| **1. Pre-flight** | Cost estimation, Partition checks | Cheap checks, fail before expensive queries |
| **2. Schema** | `*-SCH-*` | Must pass before data quality checks can run |
| **3. Critical Quality** | All rules where Severity = Critical | Pipeline blockers - run early |
| **4. Standard Quality** | Severity = High, Medium | Warnings and recommendations |
| **5. Cross-Layer** | `XLR-*`, `GLD-REC-*` | Run after individual layers pass |
| **6. Statistical** | `GLD-STA-*` | Resource-intensive, run last |

---

## 🎚️ Configurable Thresholds

All rules with numeric thresholds should be parameterized for flexibility across tables.

| Rule ID | Parameter | Default | Description |
|---------|-----------|---------|-------------|
| SLV-CMP-003 | `min_completeness_pct` | 95% | Minimum non-null percentage |
| GLD-TIM-001 | `max_variance_pct` | 20% | Maximum period-over-period variance |
| GLD-STA-004 | `std_dev_threshold` | 3 | Number of standard deviations for outlier |
| BRZ-FRS-001 | `max_staleness_hours` | 24 | Maximum data age in hours |
| SLV-RNG-007 | `max_string_length` | 1000 | Maximum allowed string length |
| GLD-PRF-004 | `max_table_growth_pct` | 50% | Maximum daily table size growth |

**Override mechanism**: Thresholds can be overridden at the table level via configuration:
```yaml
tables:
  project.dataset.financial_transactions:
    SLV-CMP-003:
      min_completeness_pct: 99.9
    GLD-TIM-001:
      max_variance_pct: 5
```

---

## 🚨 Failure Handling

Actions taken when rules fail, based on severity level.

| Severity | Pipeline Action | Notification | Ticket Creation |
|----------|-----------------|--------------|-----------------|
| **Critical** | Block pipeline | Slack alert (immediate) + Email | Auto-create P1 ticket |
| **High** | Continue with warning | Slack alert (batched) | Auto-create P2 ticket |
| **Medium** | Continue | Include in daily digest | Manual review queue |
| **Low** | Continue | Log only | No ticket |

**Quarantine behavior**: Records that fail Critical rules can optionally be routed to a quarantine table instead of blocking the entire pipeline:
- `_quarantine` suffix table receives failed records
- Pipeline continues with clean records
- Quarantine table triggers remediation workflow

---

## 🔗 Rule Dependencies

Some rules depend on others passing first. Skip dependent rules if prerequisites fail.

| Rule | Depends On | Skip Condition |
|------|------------|----------------|
| `SLV-UNQ-*` | `SLV-SCH-*` | Schema validation failed |
| `SLV-REF-*` | `SLV-UNQ-*` | Uniqueness checks failed |
| `SLV-CON-*` | `SLV-CMP-*` | Required fields are null |
| `GLD-AGG-*` | `SLV-TRN-*` | Transformation validation failed |
| `GLD-DIM-*` | `SLV-REF-*` | Referential integrity failed |
| `XLR-*` | All layer-specific rules | Any Critical rule failed |

**Dependency resolution**: The orchestrator should build a DAG of rule dependencies and execute in topological order, skipping entire branches when prerequisites fail.
