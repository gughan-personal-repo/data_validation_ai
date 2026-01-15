"""Vertex AI configuration for dv-agent.

Configures Vertex AI SDK, authentication, and execution parameters.
"""

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import yaml


class ExecutionMode(str, Enum):
    """Agent execution mode."""
    
    LOCAL = "local"      # Run locally with Python SDK
    HYBRID = "hybrid"    # Local orchestrator, remote agents
    REMOTE = "remote"    # Fully managed on Agent Engine


@dataclass
class VertexConfig:
    """Configuration for Vertex AI integration.
    
    Attributes:
        project: GCP project ID
        location: GCP region
        execution_mode: How to run agents
        orchestrator_model: Model for orchestrator agent
        reasoning_model: Model for anomaly/remediation agents
        flash_model: Model for deterministic skills
    """
    
    project: str
    location: str = "us-central1"
    execution_mode: ExecutionMode = ExecutionMode.LOCAL
    
    # Model configuration
    orchestrator_model: str = "gemini-3.0-pro"
    reasoning_model: str = "gemini-3.0-deep-think"
    flash_model: str = "gemini-3.0-flash"
    
    # Agent Engine configuration (for remote mode)
    agent_engine_endpoint: str | None = None
    
    # Budget defaults
    default_budget_usd: float = 5.0
    max_budget_usd: float = 100.0
    
    # Logging
    enable_cloud_logging: bool = True
    log_level: str = "INFO"
    
    # Timeouts
    query_timeout_seconds: int = 300
    agent_timeout_seconds: int = 600
    
    @classmethod
    def from_env(cls) -> "VertexConfig":
        """Create config from environment variables."""
        return cls(
            project=os.environ.get("DV_AGENT_PROJECT", os.environ.get("GOOGLE_CLOUD_PROJECT", "")),
            location=os.environ.get("DV_AGENT_LOCATION", "us-central1"),
            execution_mode=ExecutionMode(os.environ.get("DV_AGENT_MODE", "local")),
            orchestrator_model=os.environ.get("DV_AGENT_ORCHESTRATOR_MODEL", "gemini-3.0-pro"),
            reasoning_model=os.environ.get("DV_AGENT_REASONING_MODEL", "gemini-3.0-deep-think"),
            flash_model=os.environ.get("DV_AGENT_FLASH_MODEL", "gemini-3.0-flash"),
            agent_engine_endpoint=os.environ.get("DV_AGENT_ENGINE_ENDPOINT"),
            default_budget_usd=float(os.environ.get("DV_AGENT_DEFAULT_BUDGET", "5.0")),
            enable_cloud_logging=os.environ.get("DV_AGENT_CLOUD_LOGGING", "true").lower() == "true",
        )
    
    @classmethod
    def from_file(cls, path: str | Path) -> "VertexConfig":
        """Load config from YAML file.
        
        Args:
            path: Path to config file
            
        Returns:
            VertexConfig instance
        """
        with open(path) as f:
            data = yaml.safe_load(f)
        
        gcp = data.get("gcp", {})
        execution = data.get("execution", {})
        models = data.get("models", {})
        budgets = data.get("budgets", {})
        
        mode_str = execution.get("mode", "local")
        mode = ExecutionMode(mode_str) if mode_str in [e.value for e in ExecutionMode] else ExecutionMode.LOCAL
        
        return cls(
            project=gcp.get("project", ""),
            location=gcp.get("location", "us-central1"),
            execution_mode=mode,
            orchestrator_model=models.get("orchestrator", "gemini-3.0-pro"),
            reasoning_model=models.get("reasoning", "gemini-3.0-deep-think"),
            flash_model=models.get("flash", "gemini-3.0-flash"),
            agent_engine_endpoint=execution.get("agent_engine_endpoint"),
            default_budget_usd=budgets.get("default_usd", 5.0),
            max_budget_usd=budgets.get("max_usd", 100.0),
            enable_cloud_logging=data.get("logging", {}).get("cloud_logging", True),
            log_level=data.get("logging", {}).get("level", "INFO"),
        )
    
    @classmethod
    def load(cls, config_path: str | Path | None = None) -> "VertexConfig":
        """Load config from file or environment.
        
        Priority:
        1. Explicit path argument
        2. ~/.dv-agent/config.yaml
        3. Environment variables
        
        Args:
            config_path: Optional explicit config path
            
        Returns:
            VertexConfig instance
        """
        if config_path:
            return cls.from_file(config_path)
        
        default_path = Path.home() / ".dv-agent" / "config.yaml"
        if default_path.exists():
            return cls.from_file(default_path)
        
        return cls.from_env()
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "gcp": {
                "project": self.project,
                "location": self.location,
            },
            "execution": {
                "mode": self.execution_mode.value,
                "agent_engine_endpoint": self.agent_engine_endpoint,
            },
            "models": {
                "orchestrator": self.orchestrator_model,
                "reasoning": self.reasoning_model,
                "flash": self.flash_model,
            },
            "budgets": {
                "default_usd": self.default_budget_usd,
                "max_usd": self.max_budget_usd,
            },
            "logging": {
                "cloud_logging": self.enable_cloud_logging,
                "level": self.log_level,
            },
        }
    
    def save(self, path: str | Path) -> None:
        """Save config to YAML file.
        
        Args:
            path: Destination file path
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(path, "w") as f:
            yaml.dump(self.to_dict(), f, default_flow_style=False)
    
    def validate(self) -> list[str]:
        """Validate configuration.
        
        Returns:
            List of validation errors (empty if valid)
        """
        errors = []
        
        if not self.project:
            errors.append("GCP project is required")
        
        if self.execution_mode == ExecutionMode.REMOTE and not self.agent_engine_endpoint:
            errors.append("Agent Engine endpoint required for remote mode")
        
        if self.default_budget_usd > self.max_budget_usd:
            errors.append("Default budget cannot exceed max budget")
        
        return errors


# Default config instance (lazy loaded)
_config: VertexConfig | None = None


def get_config() -> VertexConfig:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = VertexConfig.load()
    return _config


def set_config(config: VertexConfig) -> None:
    """Set the global configuration instance."""
    global _config
    _config = config
