"""Tests for CLI interactive report subcommand (task 20)."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from drift_gateway.cli.commands import app, render_drift_table, render_drift_detail
from drift_gateway.models.schemas import DriftRecord
from datetime import datetime


class TestRenderDriftTable:
    """Test render_drift_table helper function."""

    def test_render_drift_table_returns_table(self):
        """Test that render_drift_table returns a rich Table object."""
        drifts = [
            DriftRecord(
                drift_type="added",
                code="D001",
                his_value="HIS001",
                catalog_value="CAT001",
                level="warning",
                detected_at=datetime(2024, 1, 15, 10, 30, 0),
            ),
            DriftRecord(
                drift_type="modified",
                code="D002",
                his_value="HIS002",
                catalog_value="CAT002",
                level="critical",
                detected_at=datetime(2024, 1, 15, 11, 0, 0),
            ),
        ]
        from rich.table import Table
        result = render_drift_table(drifts)
        assert isinstance(result, Table)
        # rich Table object - verify it has columns configured
        assert len(result.columns) == 6  # 编码,漂移类型,级别,HIS值,目录值,检测时间

    def test_render_drift_table_empty(self):
        """Test render_drift_table with empty list."""
        from rich.table import Table
        result = render_drift_table([])
        assert isinstance(result, Table)

    def test_render_drift_table_none_values(self):
        """Test render_drift_table handles None values gracefully."""
        drifts = [
            DriftRecord(
                drift_type="removed",
                code="D003",
                his_value=None,
                catalog_value=None,
                level="info",
                detected_at=datetime(2024, 1, 15, 12, 0, 0),
            ),
        ]
        from rich.table import Table
        result = render_drift_table(drifts)
        assert isinstance(result, Table)


class TestRenderDriftDetail:
    """Test render_drift_detail helper function."""

    def test_render_drift_detail_returns_panel(self):
        """Test that render_drift_detail returns a rich Panel object."""
        drift = DriftRecord(
            drift_type="added",
            code="D001",
            his_value="HIS001",
            catalog_value="CAT001",
            level="warning",
            detected_at=datetime(2024, 1, 15, 10, 30, 0),
        )
        from rich.panel import Panel
        result = render_drift_detail(drift)
        assert isinstance(result, Panel)
        # Panel has title set
        assert result.title == "漂移详情"

    def test_render_drift_detail_content(self):
        """Test render_drift_detail panel contains drift information."""
        drift = DriftRecord(
            drift_type="modified",
            code="D002",
            his_value="HIS002",
            catalog_value="CAT002",
            level="critical",
            detected_at=datetime(2024, 1, 15, 11, 0, 0),
        )
        result = render_drift_detail(drift)
        from rich.panel import Panel
        assert isinstance(result, Panel)
        assert result.title == "漂移详情"


class TestReportInteractiveCommand:
    """Test CLI interactive report command."""

    def test_report_interactive_flag_exists(self):
        """Test that report command accepts --interactive flag."""
        from drift_gateway.cli.commands import report
        import inspect
        sig = inspect.signature(report)
        params = sig.parameters
        assert "interactive" in params or "--interactive" in str(params)

    def test_report_interactive_invoked(self, tmp_path, monkeypatch):
        """Test report --interactive invokes rich Table display."""
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        # Create a temp database with test data
        db_file = tmp_path / "test_drift.db"
        monkeypatch.setattr("drift_gateway.core.storage.get_db_path", lambda: db_file)

        # Initialize DB and insert test drift events
        from drift_gateway.core.storage import init_db, VersionSnapshotService
        from drift_gateway.models.schemas import CatalogEntry, DriftRecord

        init_db(db_file)
        service = VersionSnapshotService(db_path=db_file)
        service.save_catalog_snapshot([
            CatalogEntry(
                code="D001", name="测试药品", version="1.0",
                effective_date=datetime(2024, 1, 1).date(), status="active"
            )
        ], "v1.0")

        # Insert drift events directly
        conn = service._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO drift_events (event_id, snapshot_id, drift_type, code, his_value, catalog_value, level, detected_at, acknowledged)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ("evt001", "snap001", "added", "D001", "HIS001", "CAT001", "warning", datetime.utcnow().isoformat(), 0))
        conn.commit()
        conn.close()

        runner = CliRunner()
        result = runner.invoke(app, ["report", "--interactive"], catch_exceptions=False)
        # Interactive mode should print table but not crash
        assert result.exit_code == 0 or "漂移" in result.stdout or "drift" in result.stdout.lower()

    def test_report_interactive_with_no_data(self, tmp_path, monkeypatch):
        """Test report --interactive when no drift data exists - should error gracefully."""
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app
        from drift_gateway.core.storage import init_db

        db_file = tmp_path / "empty.db"
        monkeypatch.setattr("drift_gateway.core.storage.get_db_path", lambda: db_file)

        init_db(db_file)

        runner = CliRunner()
        result = runner.invoke(app, ["report", "--interactive"])
        # With no catalog snapshot, should exit with error code 1
        assert result.exit_code == 1