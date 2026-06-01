"""Tests for pagination and filtering endpoints."""
import pytest
from datetime import datetime, date
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient


class TestPaginateFunction:
    """Test the paginate helper function."""

    def test_paginate_first_page(self):
        """Test pagination returns correct first page."""
        from drift_gateway.api.routes import paginate

        items = list(range(100))
        result = paginate(items, page=1, page_size=10)

        assert result.total == 100
        assert result.page == 1
        assert result.page_size == 10
        assert result.total_pages == 10
        assert result.items == list(range(10))

    def test_paginate_middle_page(self):
        """Test pagination returns correct middle page."""
        from drift_gateway.api.routes import paginate

        items = list(range(100))
        result = paginate(items, page=5, page_size=10)

        assert result.total == 100
        assert result.page == 5
        assert result.page_size == 10
        assert result.total_pages == 10
        assert result.items == list(range(40, 50))

    def test_paginate_last_page(self):
        """Test pagination handles last page correctly."""
        from drift_gateway.api.routes import paginate

        items = list(range(95))
        result = paginate(items, page=10, page_size=10)

        assert result.total == 95
        assert result.page == 10
        assert result.total_pages == 10
        assert result.items == list(range(90, 95))

    def test_paginate_empty_list(self):
        """Test pagination with empty list."""
        from drift_gateway.api.routes import paginate

        result = paginate([], page=1, page_size=10)

        assert result.total == 0
        assert result.page == 1
        assert result.page_size == 10
        assert result.total_pages == 0
        assert result.items == []

    def test_paginate_single_page(self):
        """Test pagination when items fit in single page."""
        from drift_gateway.api.routes import paginate

        items = [1, 2, 3]
        result = paginate(items, page=1, page_size=10)

        assert result.total == 3
        assert result.page == 1
        assert result.total_pages == 1
        assert result.items == [1, 2, 3]

    def test_paginate_page_out_of_range(self):
        """Test pagination with page beyond total pages."""
        from drift_gateway.api.routes import paginate

        items = list(range(50))
        result = paginate(items, page=100, page_size=10)

        assert result.total == 50
        assert result.page == 100
        assert result.total_pages == 5
        assert result.items == []


class TestSortDriftsFunction:
    """Test the sort_drifts helper function."""

    def test_sort_by_detected_at(self):
        """Test sorting by detected_at (default desc)."""
        from drift_gateway.api.routes import sort_drifts

        drifts = [
            {"code": "A", "detected_at": "2024-01-01T10:00:00"},
            {"code": "B", "detected_at": "2024-01-03T10:00:00"},
            {"code": "C", "detected_at": "2024-01-02T10:00:00"},
        ]
        result = sort_drifts(drifts, "detected_at", reverse=True)

        assert result[0]["code"] == "B"
        assert result[1]["code"] == "C"
        assert result[2]["code"] == "A"

    def test_sort_by_code(self):
        """Test sorting by code."""
        from drift_gateway.api.routes import sort_drifts

        drifts = [
            {"code": "C", "detected_at": "2024-01-01"},
            {"code": "A", "detected_at": "2024-01-01"},
            {"code": "B", "detected_at": "2024-01-01"},
        ]
        result = sort_drifts(drifts, "code", reverse=False)

        assert result[0]["code"] == "A"
        assert result[1]["code"] == "B"
        assert result[2]["code"] == "C"

    def test_sort_by_level(self):
        """Test sorting by level."""
        from drift_gateway.api.routes import sort_drifts

        drifts = [
            {"code": "X", "level": "info", "detected_at": "2024-01-01"},
            {"code": "Y", "level": "critical", "detected_at": "2024-01-01"},
            {"code": "Z", "level": "warning", "detected_at": "2024-01-01"},
        ]
        result = sort_drifts(drifts, "level", reverse=False)

        # Alphabetical order: critical < info < warning
        assert result[0]["level"] == "critical"
        assert result[1]["level"] == "info"
        assert result[2]["level"] == "warning"


class TestDriftEndpointPagination:
    """Test /drift endpoint with pagination parameters."""

    @pytest.fixture
    def mock_drift_records(self):
        """Create mock drift records for testing."""
        return [
            {
                "code": f"CODE{i:03d}",
                "drift_type": "modified",
                "level": "warning",
                "his_value": "v1",
                "catalog_value": "v2",
                "detected_at": f"2024-01-{i+1:02d}T10:00:00",
            }
            for i in range(60)
        ]

    def test_drift_pagination_default(self, mock_drift_records):
        """Test /drift returns paginated results with defaults."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_drift_records", return_value=mock_drift_records):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/drift",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 200
                    data = response.json()
                    assert data["total"] == 60
                    assert data["page"] == 1
                    assert data["page_size"] == 50
                    assert data["total_pages"] == 2
                    assert len(data["items"]) == 50

    def test_drift_pagination_custom_page(self, mock_drift_records):
        """Test /drift with custom page parameters."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_drift_records", return_value=mock_drift_records):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/drift?page=2&page_size=10",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 200
                    data = response.json()
                    assert data["total"] == 60
                    assert data["page"] == 2
                    assert data["page_size"] == 10
                    assert data["total_pages"] == 6
                    assert len(data["items"]) == 10

    def test_drift_filter_by_level(self, mock_drift_records):
        """Test /drift filtering by level."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_drift_records", return_value=mock_drift_records):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/drift?level=warning",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 200
                    data = response.json()
                    assert data["total"] == 60

    def test_drift_invalid_level(self, mock_drift_records):
        """Test /drift with invalid level parameter."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_drift_records", return_value=mock_drift_records):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/drift?level=invalid",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 400

    def test_drift_sort_by_code(self, mock_drift_records):
        """Test /drift sorting by code."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_drift_records", return_value=mock_drift_records):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/drift?sort_by=code",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 200
                    data = response.json()
                    codes = [item["code"] for item in data["items"]]
                    assert codes == sorted(codes)


class TestReportEndpointParams:
    """Test /report endpoint with filtering parameters."""

    def test_report_without_details(self):
        """Test /report without include_details."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        mock_report_data = {
            "report_id": "R001",
            "generated_at": "2024-01-01T10:00:00",
            "total_codes": 100,
            "drift_count": 5,
            "drift_records": [{"code": "X"}],
            "summary": {"critical": 1},
        }

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_latest_report", return_value=mock_report_data):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/report",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 200
                    data = response.json()
                    # drift_records should be removed when include_details=False
                    assert "drift_records" not in data or data.get("drift_records") is None

    def test_report_with_snapshot_id(self):
        """Test /report with specific snapshot_id."""
        from fastapi.testclient import TestClient
        from drift_gateway.api.routes import app

        mock_report_data = {
            "report_id": "R002",
            "generated_at": "2024-01-02T10:00:00",
            "total_codes": 50,
            "drift_count": 2,
            "drift_records": [],
            "summary": {},
        }

        with patch("drift_gateway.api.routes.CONFIG.API_KEY", "test-key"):
            with patch("drift_gateway.core.storage.get_report_by_snapshot_id", return_value=mock_report_data):
                with TestClient(app, raise_server_exceptions=False) as client:
                    response = client.get(
                        "/report?snapshot_id=snap123",
                        headers={"X-API-Key": "test-key"},
                    )

                    assert response.status_code == 200
                    data = response.json()
                    assert data["report_id"] == "R002"
