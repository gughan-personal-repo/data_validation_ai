"""Rule configuration loader."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from data_valid_ai.models.rule import Rule, RuleSeverity, RuleLayer


@dataclass
class RuleSet:
    """A collection of validation rules."""
    
    name: str
    layer: str
    rules: list[Rule] = field(default_factory=list)
    
    def get_enabled_rules(self) -> list[Rule]:
        """Get only enabled rules."""
        return [r for r in self.rules if r.enabled]
    
    def get_by_severity(self, severity: RuleSeverity) -> list[Rule]:
        """Get rules by severity."""
        return [r for r in self.rules if r.severity == severity]
    
    def get_by_category(self, category: str) -> list[Rule]:
        """Get rules by category."""
        return [r for r in self.rules if r.category == category]


def load_rules(path: str | Path) -> RuleSet:
    """Load rules from a YAML file.
    
    Args:
        path: Path to rules YAML file
        
    Returns:
        RuleSet with loaded rules
    """
    with open(path) as f:
        data = yaml.safe_load(f)
    
    name = data.get("name", Path(path).stem)
    layer = data.get("layer", "silver")
    
    rules = []
    for rule_data in data.get("rules", []):
        # Map severity string to enum
        severity_str = rule_data.get("severity", "medium").lower()
        severity = RuleSeverity(severity_str)
        
        # Map layer string to enum
        layer_str = rule_data.get("layer", layer).lower()
        rule_layer = RuleLayer(layer_str) if layer_str in [l.value for l in RuleLayer] else RuleLayer.SILVER
        
        rule = Rule(
            id=rule_data["id"],
            name=rule_data["name"],
            description=rule_data.get("description", ""),
            severity=severity,
            layer=rule_layer,
            category=rule_data.get("category", "general"),
            sql_template=rule_data.get("sql_template"),
            parameters=rule_data.get("parameters", {}),
            threshold=rule_data.get("threshold"),
            threshold_operator=rule_data.get("threshold_operator", ">="),
            depends_on=rule_data.get("depends_on", []),
            skip_if_failed=rule_data.get("skip_if_failed", []),
            enabled=rule_data.get("enabled", True),
            tags=rule_data.get("tags", []),
        )
        rules.append(rule)
    
    return RuleSet(name=name, layer=layer, rules=rules)


def load_all_rules(rules_dir: str | Path) -> dict[str, RuleSet]:
    """Load all rule files from a directory.
    
    Args:
        rules_dir: Directory containing rule YAML files
        
    Returns:
        Dict mapping layer name to RuleSet
    """
    rules_dir = Path(rules_dir)
    rule_sets = {}
    
    for yaml_file in rules_dir.glob("*.yaml"):
        rule_set = load_rules(yaml_file)
        rule_sets[rule_set.layer] = rule_set
    
    return rule_sets
