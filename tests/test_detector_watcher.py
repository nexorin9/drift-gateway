"""
Tests for DriftMonitor file watcher functionality (Task 19).
"""
import json
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import pytest

from drift_gateway.core.detector import DriftDetector, DriftMonitor
from drift_gateway.models.schemas import CatalogEntry


class TestDriftMonitorRealtime:
    """Test real-time drift detection in DriftMonitor."""

    def setup_method(self):
        self.detector = DriftDetector(threshold=0.05)
        self.monitor = DriftMonitor(self.detector)

    def test_check_realtime_drift_returns_empty_on_first_run(self):
        """First run should return empty (no baseline to compare)."""
        entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]
        drifts = self.monitor.check_realtime_drift(entries)
        assert drifts == []

    def test_check_realtime_drift_detects_new_version(self):
        """Should detect drift when catalog version changes."""
        old_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]
        new_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240201",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]

        # First call establishes baseline
        self.monitor.check_realtime_drift(old_entries)
        # Second call should detect drift
        drifts = self.monitor.check_realtime_drift(new_entries)
        assert len(drifts) == 1
        assert drifts[0].code == "TEST01"
        assert drifts[0].drift_type == "modified"

    def test_check_realtime_drift_detects_added_code(self):
        """Should detect new codes added to catalog."""
        old_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]
        new_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            ),
            CatalogEntry(
                code="TEST02",
                name="新药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            ),
        ]

        self.monitor.check_realtime_drift(old_entries)
        drifts = self.monitor.check_realtime_drift(new_entries)
        assert len(drifts) == 1
        assert drifts[0].code == "TEST02"
        assert drifts[0].drift_type == "added"

    def test_callback_triggered_on_drift(self):
        """Registered callback should be called when drift detected."""
        callbackCalled = []

        def on_drift(drift):
            callbackCalled.append(drift)

        self.monitor.register_alert_callback(on_drift)

        old_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]
        new_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240201",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]

        self.monitor.check_realtime_drift(old_entries)
        self.monitor.check_realtime_drift(new_entries)

        assert len(callbackCalled) == 1


class TestFileWatcher:
    """Test file watching and parsing in DriftMonitor."""

    def setup_method(self):
        self.detector = DriftDetector(threshold=0.05)
        self.monitor = DriftMonitor(self.detector)

    def test_parse_watched_file_parses_valid_json(self, tmp_path):
        """Should parse a valid catalog JSON file."""
        catalog_file = tmp_path / "catalog.json"
        catalog_data = [
            {
                "code": "TEST01",
                "name": "测试药品",
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "active",
            }
        ]
        catalog_file.write_text(json.dumps(catalog_data), encoding="utf-8")

        entries = self.monitor.parse_watched_file(catalog_file)
        assert len(entries) == 1
        assert entries[0].code == "TEST01"
        assert entries[0].version == "20240101"

    def test_parse_watched_file_handles_nested_items(self, tmp_path):
        """Should parse JSON with items wrapper."""
        catalog_file = tmp_path / "catalog.json"
        catalog_data = {
            "items": [
                {
                    "code": "TEST01",
                    "name": "测试药品",
                    "version": "20240101",
                    "effective_date": "2024-01-01",
                    "status": "active",
                }
            ]
        }
        catalog_file.write_text(json.dumps(catalog_data), encoding="utf-8")

        entries = self.monitor.parse_watched_file(catalog_file)
        assert len(entries) == 1

    def test_parse_watched_file_handles_chinese_field_names(self, tmp_path):
        """Should parse JSON with Chinese field names."""
        catalog_file = tmp_path / "catalog.json"
        catalog_data = [
            {
                "医保编码": "TEST01",
                "名称": "测试药品",
                "版本号": "20240101",
                "生效日期": "2024-01-01",
                "状态": "active",
            }
        ]
        catalog_file.write_text(json.dumps(catalog_data), encoding="utf-8")

        entries = self.monitor.parse_watched_file(catalog_file)
        assert len(entries) == 1
        assert entries[0].code == "TEST01"
        assert entries[0].version == "20240101"

    def test_start_file_watcher_sets_active_flag(self, tmp_path):
        """start_file_watcher should set watcher active flag."""
        try:
            import watchfiles
        except ImportError:
            pytest.skip("watchfiles not installed")

        self.monitor.start_file_watcher(tmp_path, interval_seconds=1)
        assert self.monitor._watcher_active is True
        self.monitor.stop_watcher()

    def test_stop_file_watcher_clears_active_flag(self, tmp_path):
        """stop_watcher should clear active flag."""
        try:
            import watchfiles
        except ImportError:
            pytest.skip("watchfiles not installed")

        self.monitor.start_file_watcher(tmp_path, interval_seconds=1)
        self.monitor.stop_watcher()
        # Give time for thread to stop
        import time
        time.sleep(0.5)
        assert self.monitor._watcher_active is False

    def test_on_file_change_triggers_drift_detection(self, tmp_path):
        """on_file_change should trigger drift detection on registered entries."""
        old_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240101",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]
        new_entries = [
            CatalogEntry(
                code="TEST01",
                name="测试药品",
                version="20240201",
                effective_date=datetime.now().date(),
                status="active",
            )
        ]

        callbackCalled = []

        def on_drift(drift):
            callbackCalled.append(drift)

        self.monitor.register_alert_callback(on_drift)
        self.monitor.check_realtime_drift(old_entries)
        self.monitor.on_file_change("modified", tmp_path / "catalog.json", new_entries)

        assert len(callbackCalled) == 1


class TestWatcherWithRealFiles:
    """Integration tests using real temp files."""

    def setup_method(self):
        self.detector = DriftDetector(threshold=0.05)
        self.monitor = DriftMonitor(self.detector)

    def test_file_change_callback_with_real_file(self, tmp_path):
        """Simulate file change and verify drift detection."""
        catalog_file = tmp_path / "catalog.json"

        callback_calls = []

        def on_drift(drift):
            callback_calls.append(drift)

        # Initial content
        initial_data = [
            {
                "code": "TEST01",
                "name": "测试药品",
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "active",
            }
        ]
        catalog_file.write_text(json.dumps(initial_data), encoding="utf-8")

        entries1 = self.monitor.parse_watched_file(catalog_file)
        self.monitor.register_alert_callback(on_drift)
        self.monitor.check_realtime_drift(entries1)

        # Update content with new version
        updated_data = [
            {
                "code": "TEST01",
                "name": "测试药品",
                "version": "20240201",
                "effective_date": "2024-02-01",
                "status": "active",
            }
        ]
        catalog_file.write_text(json.dumps(updated_data), encoding="utf-8")

        entries2 = self.monitor.parse_watched_file(catalog_file)
        # on_file_change internally calls check_realtime_drift which triggers callbacks
        self.monitor.on_file_change("modified", catalog_file, entries2)

        assert len(callback_calls) == 1
        assert callback_calls[0].drift_type == "modified"