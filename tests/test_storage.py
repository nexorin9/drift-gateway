"""Tests for M2: Version Snapshot Storage Layer."""

import json
import tempfile
import os
from pathlib import Path
from datetime import datetime

import pytest

from drift_gateway.core.storage import (
    init_db,
    VersionSnapshotService,
    CatalogSnapshot,
)
from drift_gateway.models.schemas import (
    CatalogEntry,
    HisDrugEntry,
    LisMappingEntry,
    LineageNode,
    AuditEntry,
)


class TestInitDb:
    """Tests for init_db function."""

    def test_creates_database_file(self):
        """Test that init_db creates a database file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            conn = init_db(db_path)
            assert db_path.exists()
            conn.close()

    def test_creates_required_tables(self):
        """Test that all required tables are created."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            conn = init_db(db_path)
            cursor = conn.cursor()

            # Check each table exists
            tables = [
                "catalog_snapshots",
                "his_snapshots",
                "lis_snapshots",
                "drift_events",
                "lineage_nodes",
                "audit_log",
            ]
            for table in tables:
                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                    (table,)
                )
                assert cursor.fetchone() is not None, f"Table {table} not found"

            conn.close()


class TestVersionSnapshotService:
    """Tests for VersionSnapshotService class."""

    def setup_method(self):
        """Set up test fixtures."""
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test.db"
        self.service = VersionSnapshotService(db_path=self.db_path)

    def teardown_method(self):
        """Clean up test fixtures."""
        self.tmpdir.cleanup()

    def test_save_catalog_snapshot(self):
        """Test saving a catalog snapshot."""
        entries = [
            CatalogEntry(
                code="CAT001",
                name="Test Drug",
                version="v1",
                effective_date="2024-01-01",
                status="active",
            ),
            CatalogEntry(
                code="CAT002",
                name="Another Drug",
                version="v1",
                effective_date="2024-01-01",
                status="active",
            ),
        ]

        snapshot_id = self.service.save_catalog_snapshot(entries, "v1.0")

        assert snapshot_id is not None
        assert len(snapshot_id) > 0

    def test_get_latest_catalog_snapshot(self):
        """Test retrieving the latest catalog snapshot."""
        entries = [
            CatalogEntry(
                code="CAT001",
                name="Test Drug",
                version="v1",
                effective_date="2024-01-01",
                status="active",
            ),
        ]

        # Save a snapshot
        self.service.save_catalog_snapshot(entries, "v1.0")

        # Retrieve it
        latest = self.service.get_latest_catalog_snapshot()

        assert latest is not None
        assert latest.version == "v1.0"
        assert len(latest.entries) == 1
        assert latest.entries[0].code == "CAT001"

    def test_get_catalog_snapshot_by_version(self):
        """Test retrieving a catalog snapshot by version."""
        entries = [
            CatalogEntry(
                code="CAT001",
                name="Test Drug",
                version="v2",
                effective_date="2024-01-01",
                status="active",
            ),
        ]

        self.service.save_catalog_snapshot(entries, "v2.0")

        found = self.service.get_catalog_snapshot_by_version("v2.0")
        assert found is not None
        assert found.version == "v2.0"

        not_found = self.service.get_catalog_snapshot_by_version("v99.0")
        assert not_found is None

    def test_save_his_snapshot(self):
        """Test saving a HIS snapshot."""
        catalog_entries = [
            CatalogEntry(
                code="CAT001",
                name="Test Drug",
                version="v1",
                effective_date="2024-01-01",
                status="active",
            ),
        ]
        snapshot_id = self.service.save_catalog_snapshot(catalog_entries, "v1")

        his_entries = [
            HisDrugEntry(
                code="HIS001",
                name="Hospital Drug",
                catalog_code="CAT001",
                version="v1",
                department="Pharmacy",
            ),
        ]

        his_snapshot_id = self.service.save_his_snapshot(his_entries, snapshot_id)
        assert his_snapshot_id is not None

    def test_save_lis_snapshot(self):
        """Test saving a LIS snapshot."""
        catalog_entries = [
            CatalogEntry(
                code="CAT001",
                name="Test Drug",
                version="v1",
                effective_date="2024-01-01",
                status="active",
            ),
        ]
        snapshot_id = self.service.save_catalog_snapshot(catalog_entries, "v1")

        lis_entries = [
            LisMappingEntry(
                lis_code="LIS001",
                lis_name="Test Lab",
                catalog_code="CAT001",
                mapping_version="v1",
            ),
        ]

        lis_snapshot_id = self.service.save_lis_snapshot(lis_entries, snapshot_id)
        assert lis_snapshot_id is not None

    def test_add_lineage_node(self):
        """Test adding a lineage node."""
        node = LineageNode(
            node_id="node-001",
            code="CAT001",
            version="v1",
            source="catalog",
            timestamp=datetime.utcnow().isoformat(),
            parent_node_id=None,
        )

        node_id = self.service.add_lineage_node(node)
        assert node_id == "node-001"

    def test_query_lineage(self):
        """Test querying lineage for a code."""
        # Add multiple lineage nodes
        node1 = LineageNode(
            node_id="node-001",
            code="CAT001",
            version="v1",
            source="catalog",
            timestamp="2024-01-01T00:00:00",
            parent_node_id=None,
        )
        node2 = LineageNode(
            node_id="node-002",
            code="CAT001",
            version="v2",
            source="catalog",
            timestamp="2024-02-01T00:00:00",
            parent_node_id="node-001",
        )

        self.service.add_lineage_node(node1)
        self.service.add_lineage_node(node2)

        lineage = self.service.query_lineage("CAT001")

        assert len(lineage) == 2
        assert lineage[0].node_id == "node-001"
        assert lineage[1].node_id == "node-002"

    def test_query_lineage_empty(self):
        """Test querying lineage for non-existent code."""
        lineage = self.service.query_lineage("NONEXISTENT")
        assert lineage == []

    def test_save_audit_entry(self):
        """Test saving an audit entry."""
        entry = AuditEntry(
            entry_id="audit-001",
            operation="intake",
            code="CAT001",
            version="v1",
            operator="test_user",
            timestamp=datetime.utcnow().isoformat(),
            ip_address="127.0.0.1",
        )

        entry_id = self.service.save_audit_entry(entry)
        assert entry_id == "audit-001"

    def test_create_alignment_report(self):
        """Test creating an alignment report."""
        # Save a catalog snapshot
        entries = [
            CatalogEntry(
                code="CAT001",
                name="Test Drug",
                version="v1",
                effective_date="2024-01-01",
                status="active",
            ),
        ]
        self.service.save_catalog_snapshot(entries, "v1.0")

        # Create report
        report = self.service.create_alignment_report()

        assert report.report_id is not None
        assert report.total_codes == 1
        assert report.drift_count == 0
        assert report.summary["total_catalog_entries"] == 1


class TestCatalogSnapshot:
    """Tests for CatalogSnapshot dataclass."""

    def test_from_row(self):
        """Test creating CatalogSnapshot from database row."""
        import sqlite3

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row

            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE catalog_snapshots (
                    snapshot_id TEXT,
                    version TEXT,
                    entries_json TEXT,
                    created_at TEXT,
                    entry_count INTEGER
                )
            """)

            entries = [
                {"code": "CAT001", "name": "Drug 1", "version": "v1",
                 "effective_date": "2024-01-01", "status": "active"},
                {"code": "CAT002", "name": "Drug 2", "version": "v1",
                 "effective_date": "2024-01-01", "status": "active"},
            ]

            cursor.execute("""
                INSERT INTO catalog_snapshots
                (snapshot_id, version, entries_json, created_at, entry_count)
                VALUES (?, ?, ?, ?, ?)
            """, ("snap-001", "v1.0", json.dumps(entries), "2024-01-01T00:00:00", 2))

            cursor.execute("SELECT * FROM catalog_snapshots WHERE snapshot_id = 'snap-001'")
            row = cursor.fetchone()

            snapshot = CatalogSnapshot.from_row(row)

            assert snapshot.snapshot_id == "snap-001"
            assert snapshot.version == "v1.0"
            assert len(snapshot.entries) == 2
            assert snapshot.entries[0].code == "CAT001"

            conn.close()