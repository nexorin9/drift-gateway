"""Tests for drift_gateway CLI commands."""
import json
from pathlib import Path

import pytest


class TestCommandsStructure:
    """Test that CLI commands are properly structured."""

    def test_commands_module_importable(self):
        from drift_gateway.cli import commands
        assert commands is not None

    def test_app_is_typer_app(self):
        from drift_gateway.cli.commands import app
        # app should be a Typer instance
        assert app.__class__.__name__ == "Typer"

    def test_all_commands_exist(self):
        from drift_gateway.cli.commands import intake, check, report, serve, stop
        assert callable(intake)
        assert callable(check)
        assert callable(report)
        assert callable(serve)
        assert callable(stop)


class TestIntakeCommand:
    def test_intake_callable(self):
        from drift_gateway.cli.commands import intake
        assert callable(intake)

    def test_intake_signature(self):
        from drift_gateway.cli.commands import intake
        import inspect
        sig = inspect.signature(intake)
        # Check parameters are present
        params = list(sig.parameters.keys())
        assert "catalog" in params or "catalog_path" in params

    def test_intake_bulk_and_dry_run_params(self):
        from drift_gateway.cli.commands import intake
        import inspect
        sig = inspect.signature(intake)
        params = sig.parameters
        assert "bulk" in params or "--bulk" in str(params)
        assert "dry_run" in params or "--dry-run" in str(params)


class TestCheckCommand:
    def test_check_callable(self):
        from drift_gateway.cli.commands import check
        assert callable(check)

    def test_check_signature(self):
        from drift_gateway.cli.commands import check
        import inspect
        sig = inspect.signature(check)
        params = list(sig.parameters.keys())
        assert "code" in params or "--code" in str(params)


class TestReportCommand:
    def test_report_callable(self):
        from drift_gateway.cli.commands import report
        assert callable(report)

    def test_report_format_params(self):
        from drift_gateway.cli.commands import report
        import inspect
        sig = inspect.signature(report)
        params = sig.parameters
        assert "format" in params or "--format" in str(params)


class TestServeCommand:
    def test_serve_callable(self):
        from drift_gateway.cli.commands import serve
        assert callable(serve)

    def test_serve_signature(self):
        from drift_gateway.cli.commands import serve
        import inspect
        sig = inspect.signature(serve)
        params = sig.parameters
        assert "host" in params or "--host" in str(params)
        assert "port" in params or "--port" in str(params)


class TestStopCommand:
    def test_stop_callable(self):
        from drift_gateway.cli.commands import stop
        assert callable(stop)


class TestCLIIntegration:
    """Integration tests for CLI using Typer's ClickRunner."""

    def test_intake_help_via_app(self):
        """Test intake command help via Typer runner."""
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        runner = CliRunner()
        result = runner.invoke(app, ["intake", "--help"])
        assert result.exit_code == 0
        assert "intake" in result.stdout.lower()

    def test_check_help_via_app(self):
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        runner = CliRunner()
        result = runner.invoke(app, ["check", "--help"])
        assert result.exit_code == 0
        assert "check" in result.stdout.lower()

    def test_report_help_via_app(self):
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        runner = CliRunner()
        result = runner.invoke(app, ["report", "--help"])
        assert result.exit_code == 0
        assert "report" in result.stdout.lower()

    def test_serve_help_via_app(self):
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        runner = CliRunner()
        result = runner.invoke(app, ["serve", "--help"])
        assert result.exit_code == 0
        assert "serve" in result.stdout.lower()

    def test_intake_requires_data_source(self):
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        runner = CliRunner()
        result = runner.invoke(app, ["intake"])
        assert result.exit_code != 0

    def test_intake_dry_run_works(self, tmp_path):
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        catalog_file = tmp_path / "catalog.json"
        catalog_file.write_text(json.dumps([
            {"code": "D001", "name": "测试药品", "version": "1.0", "effective_date": "2024-01-01", "status": "active"}
        ]))

        runner = CliRunner()
        result = runner.invoke(app, ["intake", "--catalog", str(catalog_file), "--dry-run"])
        assert result.exit_code == 0
        assert "Catalog entries: 1" in result.stdout or "DRY-RUN" in result.stdout

    def test_check_requires_code(self):
        from typer.testing import CliRunner
        from drift_gateway.cli.commands import app

        runner = CliRunner()
        result = runner.invoke(app, ["check"])
        assert result.exit_code != 0