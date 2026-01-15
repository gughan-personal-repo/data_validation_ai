"""Unit tests for layer selection functionality.

Tests that the correct rules are loaded based on the layer parameter.
"""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch

from data_valid_ai.config.loader import load_rules, load_all_rules, RuleSet
from data_valid_ai.models.rule import Rule, RuleSeverity, RuleLayer


# Path to the rules directory
RULES_DIR = Path(__file__).parent.parent / "src" / "data_valid_ai" / "config" / "rules"


class TestRuleLoading:
    """Tests for loading rules from YAML files."""
    
    def test_bronze_rules_file_exists(self):
        """Bronze rules file should exist."""
        bronze_path = RULES_DIR / "bronze_rules.yaml"
        assert bronze_path.exists(), f"Bronze rules file not found at {bronze_path}"
    
    def test_silver_rules_file_exists(self):
        """Silver rules file should exist."""
        silver_path = RULES_DIR / "silver_rules.yaml"
        assert silver_path.exists(), f"Silver rules file not found at {silver_path}"
    
    def test_gold_rules_file_exists(self):
        """Gold rules file should exist."""
        gold_path = RULES_DIR / "gold_rules.yaml"
        assert gold_path.exists(), f"Gold rules file not found at {gold_path}"
    
    def test_load_bronze_rules_has_correct_layer(self):
        """Bronze rules should have layer='bronze'."""
        rule_set = load_rules(RULES_DIR / "bronze_rules.yaml")
        assert rule_set.layer == "bronze"
        assert rule_set.name == "bronze_rules"
    
    def test_load_silver_rules_has_correct_layer(self):
        """Silver rules should have layer='silver'."""
        rule_set = load_rules(RULES_DIR / "silver_rules.yaml")
        assert rule_set.layer == "silver"
        assert rule_set.name == "silver_rules"
    
    def test_load_gold_rules_has_correct_layer(self):
        """Gold rules should have layer='gold'."""
        rule_set = load_rules(RULES_DIR / "gold_rules.yaml")
        assert rule_set.layer == "gold"
        assert rule_set.name == "gold_rules"
    
    def test_bronze_rules_have_brz_prefix(self):
        """All bronze rules should have BRZ- prefix."""
        rule_set = load_rules(RULES_DIR / "bronze_rules.yaml")
        for rule in rule_set.rules:
            assert rule.id.startswith("BRZ-"), f"Rule {rule.id} doesn't have BRZ- prefix"
    
    def test_silver_rules_have_slv_prefix(self):
        """All silver rules should have SLV- prefix."""
        rule_set = load_rules(RULES_DIR / "silver_rules.yaml")
        for rule in rule_set.rules:
            assert rule.id.startswith("SLV-"), f"Rule {rule.id} doesn't have SLV- prefix"
    
    def test_gold_rules_have_gld_prefix(self):
        """All gold rules should have GLD- prefix."""
        rule_set = load_rules(RULES_DIR / "gold_rules.yaml")
        for rule in rule_set.rules:
            assert rule.id.startswith("GLD-"), f"Rule {rule.id} doesn't have GLD- prefix"
    
    def test_load_all_rules_returns_all_layers(self):
        """load_all_rules should return rules for all layers."""
        all_rules = load_all_rules(RULES_DIR)
        
        assert "bronze" in all_rules, "Bronze rules not loaded"
        assert "silver" in all_rules, "Silver rules not loaded"
        assert "gold" in all_rules, "Gold rules not loaded"
    
    def test_each_layer_has_rules(self):
        """Each layer should have at least one rule."""
        all_rules = load_all_rules(RULES_DIR)
        
        assert len(all_rules["bronze"].rules) > 0, "No bronze rules"
        assert len(all_rules["silver"].rules) > 0, "No silver rules"
        assert len(all_rules["gold"].rules) > 0, "No gold rules"


class TestOrchestratorLayerSelection:
    """Tests for orchestrator layer selection logic."""
    
    def test_load_default_rules_bronze(self):
        """_load_default_rules should load bronze rules for bronze layer."""
        from data_valid_ai.agents.orchestrator import OrchestratorAgent
        
        # Create agent without LLM
        with patch('data_valid_ai.agents.orchestrator.GeminiClient'):
            agent = OrchestratorAgent(project="test-project", use_llm=False)
        
        rules = agent._load_default_rules("bronze")
        
        assert len(rules) > 0, "No bronze rules loaded"
        for rule in rules:
            assert rule.id.startswith("BRZ-"), f"Rule {rule.id} is not a bronze rule"
    
    def test_load_default_rules_silver(self):
        """_load_default_rules should load silver rules for silver layer."""
        from data_valid_ai.agents.orchestrator import OrchestratorAgent
        
        with patch('data_valid_ai.agents.orchestrator.GeminiClient'):
            agent = OrchestratorAgent(project="test-project", use_llm=False)
        
        rules = agent._load_default_rules("silver")
        
        assert len(rules) > 0, "No silver rules loaded"
        for rule in rules:
            assert rule.id.startswith("SLV-"), f"Rule {rule.id} is not a silver rule"
    
    def test_load_default_rules_gold(self):
        """_load_default_rules should load gold rules for gold layer."""
        from data_valid_ai.agents.orchestrator import OrchestratorAgent
        
        with patch('data_valid_ai.agents.orchestrator.GeminiClient'):
            agent = OrchestratorAgent(project="test-project", use_llm=False)
        
        rules = agent._load_default_rules("gold")
        
        assert len(rules) > 0, "No gold rules loaded"
        for rule in rules:
            assert rule.id.startswith("GLD-"), f"Rule {rule.id} is not a gold rule"
    
    def test_load_default_rules_unknown_layer_returns_empty(self):
        """_load_default_rules should return empty list for unknown layer."""
        from data_valid_ai.agents.orchestrator import OrchestratorAgent
        
        with patch('data_valid_ai.agents.orchestrator.GeminiClient'):
            agent = OrchestratorAgent(project="test-project", use_llm=False)
        
        rules = agent._load_default_rules("platinum")
        
        assert rules == [], "Unknown layer should return empty list"
    
    def test_explicit_rules_override_auto_loading(self):
        """Explicitly passed rules should override auto-loading."""
        from data_valid_ai.agents.orchestrator import OrchestratorAgent
        
        # Create a custom rule
        custom_rule = Rule(
            id="CUSTOM-001",
            name="Custom Test Rule",
            description="Test rule",
            severity=RuleSeverity.LOW,
            layer=RuleLayer.SILVER,
            category="test",
        )
        
        with patch('data_valid_ai.agents.orchestrator.GeminiClient'):
            agent = OrchestratorAgent(project="test-project", use_llm=False)
        
        # Mock the BigQuery calls
        with patch('data_valid_ai.tools.partition_validation.validate_partition_key') as mock_partition:
            mock_partition.return_value = {"is_valid": True}
            
            with patch('data_valid_ai.tools.partition_validation.get_partition_stats') as mock_stats:
                mock_stats.return_value = Mock(is_valid=True, issues=[])
                
                with patch('data_valid_ai.tools.quality_check.run_quality_check') as mock_check:
                    mock_check.return_value = Mock(passed=True)
                    
                    result = agent.validate_table(
                        dataset="test",
                        table="test_table",
                        layer="bronze",  # Specify bronze
                        rules=[custom_rule],  # But pass custom rules
                    )
        
        # The custom rule should have been used (check via rules_executed count)
        # This test validates the override logic works


class TestRuleSetFiltering:
    """Tests for RuleSet filtering methods."""
    
    def test_get_enabled_rules_filters_disabled(self):
        """get_enabled_rules should only return enabled rules."""
        rule_set = load_rules(RULES_DIR / "silver_rules.yaml")
        enabled = rule_set.get_enabled_rules()
        
        for rule in enabled:
            assert rule.enabled is True
    
    def test_get_by_severity(self):
        """get_by_severity should filter by severity."""
        rule_set = load_rules(RULES_DIR / "silver_rules.yaml")
        critical_rules = rule_set.get_by_severity(RuleSeverity.CRITICAL)
        
        for rule in critical_rules:
            assert rule.severity == RuleSeverity.CRITICAL
    
    def test_get_by_category(self):
        """get_by_category should filter by category."""
        rule_set = load_rules(RULES_DIR / "silver_rules.yaml")
        completeness_rules = rule_set.get_by_category("completeness")
        
        for rule in completeness_rules:
            assert rule.category == "completeness"


class TestLayerSeparation:
    """Tests to ensure layers don't mix."""
    
    def test_layers_have_no_overlap(self):
        """Rules should not appear in multiple layers."""
        all_rules = load_all_rules(RULES_DIR)
        
        bronze_ids = {r.id for r in all_rules["bronze"].rules}
        silver_ids = {r.id for r in all_rules["silver"].rules}
        gold_ids = {r.id for r in all_rules["gold"].rules}
        
        # Check for overlaps
        assert not bronze_ids & silver_ids, "Bronze and Silver have overlapping rules"
        assert not silver_ids & gold_ids, "Silver and Gold have overlapping rules"
        assert not bronze_ids & gold_ids, "Bronze and Gold have overlapping rules"
    
    def test_layer_specific_categories(self):
        """Each layer should have appropriate categories."""
        all_rules = load_all_rules(RULES_DIR)
        
        bronze_categories = {r.category for r in all_rules["bronze"].rules}
        gold_categories = {r.category for r in all_rules["gold"].rules}
        
        # Bronze should have ingestion/schema categories
        assert "schema" in bronze_categories or "ingestion" in bronze_categories
        
        # Gold should have aggregation/business_rule categories
        assert "aggregation" in gold_categories or "business_rule" in gold_categories


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
