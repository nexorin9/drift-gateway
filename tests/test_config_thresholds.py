"""Test configurable thresholds — DRIFT_THRESHOLD, COEXISTENCE_BUFFER_DAYS."""

import pytest
from datetime import date, datetime
from unittest.mock import patch
from drift_gateway.core.detector import DriftDetector
from drift_gateway.core.router import SettlementRouter
from drift_gateway.models.schemas import DriftRecord


class FakeConfig:
    """Fake config for threshold isolation."""

    def __init__(
        self,
        drift_threshold: float = 0.05,
        coexistence_buffer_days: int = 30,
    ):
        self.DRIFT_THRESHOLD = drift_threshold
        self.COEXISTENCE_BUFFER_DAYS = coexistence_buffer_days
        self.ALERT_COOLDOWN_SECONDS = 300
        self.LINEAGE_RETENTION_DAYS = 365
        self.SNAPSHOT_RETENTION_DAYS = 365


# ─── DriftDetector threshold ──────────────────────────────────────────────────

def test_detector_uses_config_threshold():
    """DriftDetector should default to CONFIG.DRIFT_THRESHOLD."""
    with patch("drift_gateway.config.CONFIG", FakeConfig(drift_threshold=0.1)):
        detector = DriftDetector()
        assert detector.threshold == 0.1


def test_detector_explicit_threshold_overrides_config():
    """Explicit threshold argument should override CONFIG."""
    with patch("drift_gateway.config.CONFIG", FakeConfig(drift_threshold=0.1)):
        detector = DriftDetector(threshold=0.5)
        assert detector.threshold == 0.5


def test_detector_should_alert_respects_threshold():
    """should_alert should use config threshold for level weight comparison."""
    # info drift (weight=0.1) with threshold=0.05: 0.1 >= 0.05 → triggers
    info_drift = DriftRecord(
        drift_type="modified",
        code="TEST001",
        his_value="1.0",
        catalog_value="1.1",
        level="info",
        detected_at=datetime.now(),
    )

    with patch("drift_gateway.config.CONFIG", FakeConfig(drift_threshold=0.05)):
        detector = DriftDetector()
        assert detector.should_alert(info_drift) is True

    # same drift with threshold=0.5: 0.1 >= 0.5 → does NOT trigger
    with patch("drift_gateway.config.CONFIG", FakeConfig(drift_threshold=0.5)):
        detector = DriftDetector()
        assert detector.should_alert(info_drift) is False


# ─── SettlementRouter buffer_days ───────────────────────────────────────────

def test_router_uses_config_buffer_days():
    """SettlementRouter should default to CONFIG.COEXISTENCE_BUFFER_DAYS."""
    with patch("drift_gateway.config.CONFIG", FakeConfig(coexistence_buffer_days=60)):
        router = SettlementRouter()
        assert router.buffer_days == 60


def test_router_explicit_buffer_days_overrides_config():
    """Explicit buffer_days argument should override CONFIG."""
    with patch("drift_gateway.config.CONFIG", FakeConfig(coexistence_buffer_days=60)):
        router = SettlementRouter(buffer_days=10)
        assert router.buffer_days == 10


def test_router_check_overlap_window_respects_buffer_days():
    """check_overlap_window should use config buffer_days for overlap detection."""
    old = date(2024, 1, 1)
    new = date(2024, 1, 20)  # 19 days apart

    # With buffer_days=30, 19 days <= 30 → overlap=True
    with patch("drift_gateway.config.CONFIG", FakeConfig(coexistence_buffer_days=30)):
        router = SettlementRouter()
        assert router.check_overlap_window(old, new) is True

    # With buffer_days=10, 19 days > 10 → overlap=False
    with patch("drift_gateway.config.CONFIG", FakeConfig(coexistence_buffer_days=10)):
        router = SettlementRouter()
        assert router.check_overlap_window(old, new) is False


def test_router_check_overlap_window_explicit_overrides_config():
    """Explicit buffer_days argument should override config in check_overlap_window."""
    old = date(2024, 1, 1)
    new = date(2024, 1, 20)  # 19 days apart

    with patch("drift_gateway.config.CONFIG", FakeConfig(coexistence_buffer_days=10)):
        router = SettlementRouter()
        # explicit buffer_days=30 overrides config buffer_days=10
        assert router.check_overlap_window(old, new, buffer_days=30) is True
        # without explicit, falls back to self.buffer_days (=10 from config)
        assert router.check_overlap_window(old, new) is False
