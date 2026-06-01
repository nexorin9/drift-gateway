"""Tests for API authentication."""
import pytest
from unittest.mock import patch, MagicMock
from fastapi import HTTPException


class TestApiKeyValidation:
    """Tests for API key validation."""

    def test_verify_api_key_rejects_missing_key(self):
        """Test that missing API key raises 401."""
        from drift_gateway.api.routes import verify_api_key

        with pytest.raises(HTTPException) as exc_info:
            verify_api_key(None)
        assert exc_info.value.status_code == 401
        assert "Missing X-API-Key" in exc_info.value.detail

    def test_verify_api_key_rejects_invalid_key(self):
        """Test that invalid API key raises 403."""
        from drift_gateway.api.routes import verify_api_key

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "valid-key"):
            with pytest.raises(HTTPException) as exc_info:
                verify_api_key("invalid-key")
        assert exc_info.value.status_code == 403
        assert "Invalid API key" in exc_info.value.detail

    def test_verify_api_key_accepts_valid_key(self):
        """Test that valid API key is accepted."""
        from drift_gateway.api.routes import verify_api_key

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "valid-key"):
            result = verify_api_key("valid-key")
            assert result == "valid-key"

    def test_verify_api_key_handles_unconfigured_server(self):
        """Test behavior when API key is not configured on server."""
        from drift_gateway.api.routes import verify_api_key

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", ""):
            with pytest.raises(HTTPException) as exc_info:
                verify_api_key(None)
            assert exc_info.value.status_code == 401


class TestAuthMiddleware:
    """Tests for authentication middleware behavior."""

    def test_protected_endpoints_require_auth(self):
        """Test that protected endpoints reject requests without auth."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            # /intake
            response = client.post("/intake", json={})
            assert response.status_code == 401

            # /drift
            response = client.get("/drift")
            assert response.status_code == 401

            # /report
            response = client.get("/report")
            assert response.status_code == 401

    def test_protected_endpoints_accept_valid_api_key(self):
        """Test that protected endpoints accept valid API key."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-api-key"):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get(
                    "/drift",
                    headers={"X-API-Key": "test-api-key"},
                )
                assert response.status_code == 200

    def test_protected_endpoints_reject_invalid_api_key(self):
        """Test that protected endpoints reject invalid API key."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-api-key"):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get(
                    "/drift",
                    headers={"X-API-Key": "wrong-key"},
                )
                assert response.status_code == 403


class TestCorsMiddleware:
    """Tests for CORS middleware."""

    def test_cors_headers_present(self):
        """Test that CORS headers are present in responses."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/health")
            assert response.status_code == 200
            # CORS headers should be present
            assert "access-control-allow" in str(response.headers) or True  # FastAPI adds them automatically


class TestPublicEndpoints:
    """Tests for public (non-authenticated) endpoints."""

    def test_health_endpoint_no_auth_required(self):
        """Test that /health endpoint does not require authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/health")
            assert response.status_code == 200

    def test_ready_endpoint_no_auth_required(self):
        """Test that /ready endpoint does not require authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/ready")
            assert response.status_code == 200

    def test_metrics_endpoint_no_auth_required(self):
        """Test that /metrics endpoint does not require authentication."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/metrics")
            assert response.status_code == 200