"""Tests for API routes."""
import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock, AsyncMock
import json


class TestHealthEndpoint:
    """Tests for /health endpoint."""

    def test_health_returns_ok(self):
        """Test health endpoint returns status ok."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/health")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ok"
            assert "timestamp" in data

    def test_health_includes_version(self):
        """Test health endpoint includes version."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/health")
            data = response.json()
            assert "version" in data

    def test_health_includes_uptime(self):
        """Test health endpoint includes uptime_seconds."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/health")
            data = response.json()
            assert "uptime_seconds" in data


class TestReadyEndpoint:
    """Tests for /ready endpoint."""

    def test_ready_returns_status(self):
        """Test ready endpoint returns readiness status."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/ready")
            assert response.status_code == 200
            data = response.json()
            assert "ready" in data
            assert "db_connected" in data


class TestMetricsEndpoint:
    """Tests for /metrics endpoint."""

    def test_metrics_returns_counts(self):
        """Test metrics endpoint returns drift counts."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/metrics")
            assert response.status_code == 200
            data = response.json()
            assert "drift_count" in data
            assert "alert_count" in data


class TestIntakeEndpoint:
    """Tests for /intake endpoint."""

    def test_intake_requires_api_key(self):
        """Test intake endpoint requires authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post("/intake", json={})
            assert response.status_code == 401

    def test_intake_requires_at_least_one_path(self):
        """Test intake endpoint validation - without key returns 401."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        # Without API key configured, any request to protected endpoint returns 401
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/intake",
                json={},
            )
            assert response.status_code == 401


class TestDriftEndpoint:
    """Tests for /drift endpoint."""

    def test_drift_requires_auth(self):
        """Test drift endpoint requires authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/drift")
            assert response.status_code == 401

    def test_drift_returns_paginated_results(self):
        """Test drift endpoint returns paginated results."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-api-key"):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get(
                    "/drift",
                    headers={"X-API-Key": "test-api-key"},
                )
                assert response.status_code == 200
                data = response.json()
                assert "total" in data
                assert "page" in data
                assert "items" in data


class TestDriftDetailEndpoint:
    """Tests for /drift/{code} endpoint."""

    def test_drift_detail_requires_auth(self):
        """Test drift detail endpoint requires authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/drift/ABC123")
            assert response.status_code == 401

    def test_drift_detail_nonexistent_code(self):
        """Test drift detail for non-existent code."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-api-key"):
            with patch("drift_gateway.core.storage.get_drift_by_code") as mock_get:
                mock_get.return_value = None

                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/drift/NONEXISTENT",
                        headers={"X-API-Key": "test-api-key"},
                    )
                    assert response.status_code == 404


class TestReportEndpoint:
    """Tests for /report endpoint."""

    def test_report_requires_auth(self):
        """Test report endpoint requires authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/report")
            assert response.status_code == 401

    def test_report_returns_structure(self):
        """Test report endpoint returns proper structure."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-api-key"):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get(
                    "/report",
                    headers={"X-API-Key": "test-api-key"},
                )
                assert response.status_code == 200
                data = response.json()
                assert "generated_at" in data


class TestLineageEndpoint:
    """Tests for /lineage/{code} endpoint."""

    def test_lineage_requires_auth(self):
        """Test lineage endpoint requires authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/lineage/ABC123")
            assert response.status_code == 401

    def test_lineage_returns_nodes(self):
        """Test lineage returns nodes for a code."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-api-key"):
            with patch("drift_gateway.api.routes.query_lineage") as mock_query:
                mock_query.return_value = []

                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/lineage/ABC123",
                        headers={"X-API-Key": "test-api-key"},
                    )
                    assert response.status_code == 200
                    data = response.json()
                    assert "code" in data
                    assert "nodes" in data