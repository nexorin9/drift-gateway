"""Test storage performance with indexes."""
import tempfile
import time
import pytest
from pathlib import Path

from drift_gateway.core.storage import init_db, VersionSnapshotService, get_db_path
from drift_gateway.models.schemas import CatalogEntry


def test_index_creation():
    """Test that indexes are created on init_db."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = init_db(db_path)
        cursor = conn.cursor()

        # Verify indexes exist
        cursor.execute("SELECT name FROM sqlite_master WHERE type='index'")
        indexes = [row[0] for row in cursor.fetchall()]
        conn.close()

        index_names = [idx for idx in indexes if idx.startswith('idx_')]
        assert 'idx_catalog_code' in index_names
        assert 'idx_catalog_version' in index_names
        assert 'idx_snapshots_time' in index_names
        assert 'idx_lineage_code' in index_names


def test_query_lineage_limit():
    """Test that query_lineage respects LIMIT parameter."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        service = VersionSnapshotService(db_path)

        from drift_gateway.models.schemas import LineageNode
        from datetime import datetime

        # Add many lineage nodes
        for i in range(100):
            service.add_lineage_node(LineageNode(
                node_id=f"node_{i}",
                code="TEST001",
                version=f"v{i}",
source="catalog",
                timestamp=datetime.utcnow(),
                parent_node_id=None,
            ))

        # Query with limit
        results = service.query_lineage("TEST001", limit=10)
        assert len(results) == 10


def test_transaction_batch_write():
    """Test that batch writes are committed atomically."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        service = VersionSnapshotService(db_path)

        # Create entries
        entries = [
            CatalogEntry(
                code=f"CODE{i:03d}",
                name=f"Drug {i}",
                version="v1",
                effective_date="2024-01-01",
                status="active"
            )
            for i in range(50)
        ]

        # Save should use batch transaction
        snapshot_id = service.save_catalog_snapshot(entries, "v1.0")
        assert snapshot_id is not None

        # Verify all lineage nodes were created
        lineage = service.query_lineage("CODE000")
        assert len(lineage) >= 1
