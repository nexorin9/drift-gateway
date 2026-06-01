"""Tests for config module."""

import os
import tempfile
from pathlib import Path

import pytest

from drift_gateway.config import Config, validate_config, _load_config


def test_config_defaults():
    """Test default values are set correctly."""
    config = Config()
    assert config.DRIFT_THRESHOLD == 0.05
    assert config.ALERT_COOLDOWN_SECONDS == 300
    assert config.LINEAGE_RETENTION_DAYS == 365
    assert config.COEXISTENCE_BUFFER_DAYS == 30
    assert config.SNAPSHOT_RETENTION_DAYS == 365
    assert config.PORT == 8000
    assert config.HOST == "0.0.0.0"


def test_config_load_from_toml():
    """Test loading config from TOML file."""
    config = Config()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write("""
drift_threshold = 0.1
alert_cooldown_seconds = 600
lineage_retention_days = 180
coexistence_buffer_days = 15
snapshot_retention_days = 90
""")
        f.flush()
        config.load_from_toml(Path(f.name))

    assert config.DRIFT_THRESHOLD == 0.1
    assert config.ALERT_COOLDOWN_SECONDS == 600
    assert config.LINEAGE_RETENTION_DAYS == 180
    assert config.COEXISTENCE_BUFFER_DAYS == 15
    assert config.SNAPSHOT_RETENTION_DAYS == 90


def test_config_env_override():
    """Test environment variables override TOML values."""
    os.environ["DRIFT_THRESHOLD"] = "0.15"
    os.environ["PORT"] = "9000"
    try:
        config = _load_config()
        assert config.DRIFT_THRESHOLD == 0.15
        assert config.PORT == 9000
    finally:
        del os.environ["DRIFT_THRESHOLD"]
        del os.environ["PORT"]


def test_validate_config_valid():
    """Test validate_config returns no errors for valid config."""
    config = Config()
    config.DB_PATH = "data/test.db"

    errors = validate_config()
    assert len(errors) == 0


def test_validate_config_port_range():
    """Test validate_config catches invalid port."""
    config = Config()
    config.PORT = 0

    errors = validate_config(config)
    assert any("PORT" in e for e in errors)


def test_validate_config_threshold_range():
    """Test validate_config catches invalid drift threshold."""
    config = Config()
    config.DRIFT_THRESHOLD = 1.5

    errors = validate_config(config)
    assert any("DRIFT_THRESHOLD" in e for e in errors)