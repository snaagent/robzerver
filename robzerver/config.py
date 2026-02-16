"""Configuration loader with zero-config defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_DEFAULT_CONFIG = Path(__file__).parent.parent / "config" / "default.yaml"


@dataclass
class SystemCollectorConfig:
    enabled: bool = True
    interval: float = 1.0


@dataclass
class ROS2CollectorConfig:
    enabled: bool = True
    auto_discover: bool = True
    topics: list[str] = field(default_factory=list)
    diagnostics_topic: str = "/diagnostics"


@dataclass
class CollectorsConfig:
    system: SystemCollectorConfig = field(default_factory=SystemCollectorConfig)
    ros2: ROS2CollectorConfig = field(default_factory=ROS2CollectorConfig)


@dataclass
class BlackboxConfig:
    enabled: bool = True
    buffer_duration: int = 60
    post_duration: int = 60
    topics: list[str] = field(default_factory=list)
    max_file_size_mb: int = 500
    output_dir: str = "./robzerver_incidents"


@dataclass
class RuleConfig:
    name: str = ""
    condition: str = ""
    action: str = "trigger_blackbox"
    severity: str = "warning"


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    port: int = 8080
    open_browser: bool = True


@dataclass
class Config:
    collectors: CollectorsConfig = field(default_factory=CollectorsConfig)
    blackbox: BlackboxConfig = field(default_factory=BlackboxConfig)
    rules: list[RuleConfig] = field(default_factory=list)
    server: ServerConfig = field(default_factory=ServerConfig)


def _merge_dict(base: dict, override: dict) -> dict:
    """Deep merge override into base."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _merge_dict(result[key], value)
        else:
            result[key] = value
    return result


def _dict_to_config(data: dict[str, Any]) -> Config:
    """Convert a raw dict to Config dataclass."""
    collectors_data = data.get("collectors", {})
    system_data = collectors_data.get("system", {})
    ros2_data = collectors_data.get("ros2", {})

    blackbox_data = data.get("blackbox", {})
    server_data = data.get("server", {})
    rules_data = data.get("rules", []) or []

    return Config(
        collectors=CollectorsConfig(
            system=SystemCollectorConfig(**system_data),
            ros2=ROS2CollectorConfig(**ros2_data),
        ),
        blackbox=BlackboxConfig(**blackbox_data),
        rules=[RuleConfig(**r) for r in rules_data],
        server=ServerConfig(**server_data),
    )


def load_config(config_path: str | None = None) -> Config:
    """Load configuration with zero-config defaults.

    Priority: explicit path > ./robzerver.yaml > defaults
    """
    # Load defaults
    with open(_DEFAULT_CONFIG) as f:
        base = yaml.safe_load(f)

    # Look for user config
    user_config: dict = {}
    if config_path and os.path.exists(config_path):
        with open(config_path) as f:
            user_config = yaml.safe_load(f) or {}
    elif os.path.exists("robzerver.yaml"):
        with open("robzerver.yaml") as f:
            user_config = yaml.safe_load(f) or {}

    merged = _merge_dict(base, user_config)
    return _dict_to_config(merged)
