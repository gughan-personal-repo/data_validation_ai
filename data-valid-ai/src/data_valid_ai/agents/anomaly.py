"""Anomaly Detection Agent - Statistical analysis and pattern detection.

Uses Gemini for complex statistical reasoning and
trend analysis on data quality metrics.
"""

from typing import Any

from google.cloud import bigquery

from data_valid_ai.vertex.gemini_client import GeminiClient


class AnomalyAgent:
    """Agent for detecting data anomalies using statistical analysis.
    
    Analyzes data distributions, detects outliers, identifies trend breaks,
    and monitors for data drift. Uses Gemini LLM to interpret statistical
    findings and provide actionable insights.
    
    Attributes:
        project: GCP project ID
        model_name: Gemini model to use for reasoning
        gemini: GeminiClient instance for LLM calls
        use_llm: Whether to use LLM for interpretation
    """
    
    def __init__(
        self,
        project: str,
        location: str = "us-central1",
        model_name: str = "gemini-2.0-flash",
        use_llm: bool = True,
    ) -> None:
        """Initialize the anomaly agent.
        
        Args:
            project: GCP project ID
            location: GCP region for Vertex AI
            model_name: Gemini model name
            use_llm: Whether to enable LLM interpretation (can be disabled for testing)
        """
        self.project = project
        self.model_name = model_name
        self.use_llm = use_llm
        
        # Initialize Gemini client for LLM reasoning
        if use_llm:
            self.gemini = GeminiClient(
                project=project,
                location=location,
                model_name=model_name,
            )
        else:
            self.gemini = None
    
    def analyze_distribution(
        self,
        dataset: str,
        table: str,
        column: str,
    ) -> dict[str, Any]:
        """Analyze the distribution of a numeric column.
        
        Args:
            dataset: BigQuery dataset
            table: Table name
            column: Column to analyze
            
        Returns:
            Distribution statistics
        """
        client = bigquery.Client(project=self.project)
        
        sql = f"""
        SELECT
            COUNT(*) as row_count,
            AVG({column}) as mean,
            STDDEV({column}) as stddev,
            MIN({column}) as min_val,
            MAX({column}) as max_val,
            APPROX_QUANTILES({column}, 4)[OFFSET(1)] as q1,
            APPROX_QUANTILES({column}, 4)[OFFSET(2)] as median,
            APPROX_QUANTILES({column}, 4)[OFFSET(3)] as q3
        FROM `{self.project}.{dataset}.{table}`
        WHERE {column} IS NOT NULL
        """
        
        results = list(client.query(sql).result())
        
        if not results:
            return {"error": "No data found"}
        
        row = dict(results[0])
        
        # Calculate IQR and outlier bounds
        q1 = row["q1"] or 0
        q3 = row["q3"] or 0
        iqr = q3 - q1
        lower_bound = q1 - 1.5 * iqr
        upper_bound = q3 + 1.5 * iqr
        
        stats = {
            "column": column,
            "row_count": row["row_count"],
            "mean": float(row["mean"]) if row["mean"] else None,
            "stddev": float(row["stddev"]) if row["stddev"] else None,
            "min": float(row["min_val"]) if row["min_val"] else None,
            "max": float(row["max_val"]) if row["max_val"] else None,
            "q1": float(q1),
            "median": float(row["median"]) if row["median"] else None,
            "q3": float(q3),
            "iqr": float(iqr),
            "outlier_bounds": {
                "lower": float(lower_bound),
                "upper": float(upper_bound),
            },
        }
        
        # Use LLM to interpret the distribution
        if self.use_llm and self.gemini:
            interpretation = self.gemini.interpret_anomaly(
                stats=stats,
                anomaly_type="distribution",
            )
            stats["llm_interpretation"] = interpretation
        
        return stats
    
    def detect_outliers(
        self,
        dataset: str,
        table: str,
        column: str,
        method: str = "iqr",
        threshold: float = 3.0,
    ) -> dict[str, Any]:
        """Detect outliers in a column.
        
        Args:
            dataset: BigQuery dataset
            table: Table name
            column: Column to check
            method: Detection method (iqr or zscore)
            threshold: Threshold for z-score method
            
        Returns:
            Outlier detection results
        """
        client = bigquery.Client(project=self.project)
        
        if method == "zscore":
            sql = f"""
            WITH stats AS (
                SELECT
                    AVG({column}) as mean,
                    STDDEV({column}) as stddev
                FROM `{self.project}.{dataset}.{table}`
                WHERE {column} IS NOT NULL
            )
            SELECT 
                *,
                ABS(({column} - stats.mean) / NULLIF(stats.stddev, 0)) as zscore
            FROM `{self.project}.{dataset}.{table}`, stats
            WHERE ABS(({column} - stats.mean) / NULLIF(stats.stddev, 0)) > {threshold}
            LIMIT 100
            """
        else:  # IQR method
            sql = f"""
            WITH bounds AS (
                SELECT
                    APPROX_QUANTILES({column}, 4)[OFFSET(1)] - 
                        1.5 * (APPROX_QUANTILES({column}, 4)[OFFSET(3)] - 
                               APPROX_QUANTILES({column}, 4)[OFFSET(1)]) as lower_bound,
                    APPROX_QUANTILES({column}, 4)[OFFSET(3)] + 
                        1.5 * (APPROX_QUANTILES({column}, 4)[OFFSET(3)] - 
                               APPROX_QUANTILES({column}, 4)[OFFSET(1)]) as upper_bound
                FROM `{self.project}.{dataset}.{table}`
                WHERE {column} IS NOT NULL
            )
            SELECT t.*
            FROM `{self.project}.{dataset}.{table}` t, bounds
            WHERE {column} < bounds.lower_bound OR {column} > bounds.upper_bound
            LIMIT 100
            """
        
        results = list(client.query(sql).result())
        outliers = [dict(row) for row in results]
        
        result = {
            "column": column,
            "method": method,
            "threshold": threshold if method == "zscore" else "1.5*IQR",
            "outlier_count": len(outliers),
            "sample_outliers": outliers[:10],
            "has_outliers": len(outliers) > 0,
        }
        
        # Use LLM to interpret outliers if found
        if self.use_llm and self.gemini and result["has_outliers"]:
            interpretation = self.gemini.interpret_anomaly(
                stats=result,
                anomaly_type="outlier",
            )
            result["llm_interpretation"] = interpretation
        
        return result
    
    def detect_trend_break(
        self,
        dataset: str,
        table: str,
        metric_column: str,
        date_column: str,
        lookback_days: int = 30,
        variance_threshold: float = 2.0,
    ) -> dict[str, Any]:
        """Detect trend breaks in time-series data.
        
        Args:
            dataset: BigQuery dataset
            table: Table name
            metric_column: Column with metric values
            date_column: Date/timestamp column
            lookback_days: Number of days to analyze
            variance_threshold: Std deviations for anomaly
            
        Returns:
            Trend break detection results
        """
        client = bigquery.Client(project=self.project)
        
        sql = f"""
        WITH daily_metrics AS (
            SELECT
                DATE({date_column}) as date,
                AVG({metric_column}) as daily_avg
            FROM `{self.project}.{dataset}.{table}`
            WHERE DATE({date_column}) >= DATE_SUB(CURRENT_DATE(), INTERVAL {lookback_days} DAY)
            GROUP BY 1
            ORDER BY 1
        ),
        stats AS (
            SELECT
                AVG(daily_avg) as mean,
                STDDEV(daily_avg) as stddev
            FROM daily_metrics
        )
        SELECT
            dm.date,
            dm.daily_avg,
            stats.mean,
            stats.stddev,
            (dm.daily_avg - stats.mean) / NULLIF(stats.stddev, 0) as zscore,
            CASE 
                WHEN ABS((dm.daily_avg - stats.mean) / NULLIF(stats.stddev, 0)) > {variance_threshold}
                THEN TRUE ELSE FALSE
            END as is_anomaly
        FROM daily_metrics dm, stats
        ORDER BY dm.date
        """
        
        results = list(client.query(sql).result())
        
        anomalies = [
            {
                "date": str(row["date"]),
                "value": float(row["daily_avg"]),
                "zscore": float(row["zscore"]) if row["zscore"] else 0,
            }
            for row in results
            if row["is_anomaly"]
        ]
        
        return {
            "metric_column": metric_column,
            "date_column": date_column,
            "lookback_days": lookback_days,
            "variance_threshold": variance_threshold,
            "anomaly_count": len(anomalies),
            "anomalies": anomalies,
            "has_trend_break": len(anomalies) > 0,
        }
    
    def detect_data_drift(
        self,
        dataset: str,
        table: str,
        column: str,
        baseline_days: int = 30,
        comparison_days: int = 7,
    ) -> dict[str, Any]:
        """Detect drift in data distribution.
        
        Compares recent data distribution to historical baseline.
        
        Args:
            dataset: BigQuery dataset
            table: Table name
            column: Column to check for drift
            baseline_days: Days for baseline period
            comparison_days: Days for comparison period
            
        Returns:
            Data drift analysis
        """
        client = bigquery.Client(project=self.project)
        
        # This is a simplified drift detection
        # In production, consider PSI, KL divergence, etc.
        sql = f"""
        WITH baseline AS (
            SELECT
                AVG({column}) as mean,
                STDDEV({column}) as stddev
            FROM `{self.project}.{dataset}.{table}`
            WHERE _PARTITIONTIME >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {baseline_days} DAY)
              AND _PARTITIONTIME < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {comparison_days} DAY)
        ),
        recent AS (
            SELECT
                AVG({column}) as mean,
                STDDEV({column}) as stddev
            FROM `{self.project}.{dataset}.{table}`
            WHERE _PARTITIONTIME >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {comparison_days} DAY)
        )
        SELECT
            baseline.mean as baseline_mean,
            baseline.stddev as baseline_stddev,
            recent.mean as recent_mean,
            recent.stddev as recent_stddev,
            ABS(recent.mean - baseline.mean) / NULLIF(baseline.stddev, 0) as mean_drift_zscore
        FROM baseline, recent
        """
        
        try:
            results = list(client.query(sql).result())
            
            if not results:
                return {"error": "Insufficient data for drift detection"}
            
            row = dict(results[0])
            drift_zscore = float(row["mean_drift_zscore"]) if row["mean_drift_zscore"] else 0
            
            return {
                "column": column,
                "baseline_period_days": baseline_days,
                "comparison_period_days": comparison_days,
                "baseline_mean": float(row["baseline_mean"]) if row["baseline_mean"] else None,
                "recent_mean": float(row["recent_mean"]) if row["recent_mean"] else None,
                "mean_drift_zscore": drift_zscore,
                "has_drift": abs(drift_zscore) > 2.0,
                "drift_severity": "high" if abs(drift_zscore) > 3 else 
                                 "medium" if abs(drift_zscore) > 2 else "low",
            }
        except Exception as e:
            return {"error": str(e)}
