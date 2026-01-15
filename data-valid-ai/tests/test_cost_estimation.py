"""Tests for cost estimation tool."""

import pytest


class TestCostEstimation:
    """Tests for cost estimation functionality."""
    
    def test_check_query_efficiency_select_star(self):
        """Test detection of SELECT *."""
        from data_valid_ai.tools.cost_estimation import check_query_efficiency
        
        result = check_query_efficiency("SELECT * FROM my_table")
        
        assert not result["is_efficient"]
        assert "SELECT * detected" in result["issues"][0]
        assert len(result["suggestions"]) > 0
    
    def test_check_query_efficiency_no_where(self):
        """Test detection of missing WHERE clause."""
        from data_valid_ai.tools.cost_estimation import check_query_efficiency
        
        result = check_query_efficiency("SELECT id, name FROM my_table")
        
        assert not result["is_efficient"]
        assert "No WHERE clause" in result["issues"][0]
    
    def test_check_query_efficiency_good_query(self):
        """Test efficient query passes."""
        from data_valid_ai.tools.cost_estimation import check_query_efficiency
        
        result = check_query_efficiency(
            "SELECT id, name FROM my_table WHERE date = '2024-01-01'"
        )
        
        assert result["is_efficient"]
        assert len(result["issues"]) == 0
    
    def test_check_query_efficiency_cross_join(self):
        """Test detection of CROSS JOIN."""
        from data_valid_ai.tools.cost_estimation import check_query_efficiency
        
        result = check_query_efficiency(
            "SELECT * FROM table1 CROSS JOIN table2"
        )
        
        assert not result["is_efficient"]
        assert any("CROSS JOIN" in issue for issue in result["issues"])
