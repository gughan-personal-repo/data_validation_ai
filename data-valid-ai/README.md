# data-valid-ai

AI-powered data validation framework for BigQuery medallion architecture on Vertex AI.

## Features

- **Left-Shift Validation**: Catch issues before data loads
- **3 AI Agents**: Orchestrator, Anomaly Detection, Remediation (powered by Gemini)
- **6 Deterministic Skills**: Cost, Partition, Schema, Quality, Reconciliation, Reporting
- **Vertex AI Native**: Deep integration with Gemini and Agent Engine
- **MCP Support**: Standard protocol for CLI integration

## Installation

```bash
pip install data-valid-ai
```

## Quick Start

```python
from data_valid_ai import validate_table

result = validate_table(
    project="my-project",
    dataset="my_dataset",
    table="my_table",
    layer="silver"
)

print(result.passed)
print(result.violations)
```

## CLI Usage

```bash
# Run validation
data-valid-ai validate my-project.my_dataset.my_table

# Check query cost
data-valid-ai check-cost "SELECT * FROM my_table"

# Start MCP server
data-valid-ai serve
```

## Configuration

Create `~/.data-valid-ai/config.yaml`:

```yaml
gcp:
  project: my-project
  location: us-central1

budgets:
  default_usd: 5.00

execution:
  mode: local  # local | hybrid | remote
```

## License

Apache 2.0
