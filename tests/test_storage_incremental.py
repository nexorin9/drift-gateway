"""Tests for storage incremental snapshot functionality (Task 17)."""

import pytest
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from drift_gateway.core.storage import (
    VersionSnapshotService,
    IncrementalSnapshot,
    CatalogSnapshot,
    CatalogEntry,
)


class TestIncrementalSnapshot:
    """Test incremental snapshot computation."""

    def test_compute_incremental_all_added(self):
        """New entries only -> all considered added."""
        old_entries = []
        new_entries = [
            CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
            CatalogEntry(code="C002", name="药品B", version="v1", effective_date="2026-01-01", status="active"),
        ]
        service = VersionSnapshotService()
        result = service.compute_incremental_snapshot(old_entries, new_entries)

        assert result.added_count == 2
        assert result.removed_count == 0
        assert result.modified_count == 0
        assert len(result.added_entries) == 2

    def test_compute_incremental_all_removed(self):
        """Old entries with no new entries -> all considered removed."""
        old_entries = [
            CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
            CatalogEntry(code="C002", name="药品B", version="v1", effective_date="2026-01-01", status="active"),
        ]
        new_entries = []
        service = VersionSnapshotService()
        result = service.compute_incremental_snapshot(old_entries, new_entries)

        assert result.added_count == 0
        assert result.removed_count == 2
        assert result.modified_count == 0

    def test_compute_incremental_modified(self):
        """Entry exists in both but version differs -> modified."""
        old_entries = [
            CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
        ]
        new_entries = [
            CatalogEntry(code="C001", name="药品A", version="v2", effective_date="2026-01-01", status="active"),
        ]
        service = VersionSnapshotService()
        result = service.compute_incremental_snapshot(old_entries, new_entries)

        assert result.added_count == 0
        assert result.removed_count == 0
        assert result.modified_count == 1
        assert result.modified_entries[0].version == "v2"

    def test_compute_incremental_mixed(self):
        """Mixed additions, removals, and modifications."""
        old_entries = [
            CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
            CatalogEntry(code="C002", name="药品B", version="v1", effective_date="2026-01-01", status="active"),
            CatalogEntry(code="C003", name="药品C", version="v1", effective_date="2026-01-01", status="active"),
        ]
        new_entries = [
            CatalogEntry(code="C001", name="药品A", version="v2", effective_date="2026-01-01", status="active"),  # modified
            CatalogEntry(code="C002", name="药品B", version="v1", effective_date="2026-01-01", status="active"),  # unchanged
            CatalogEntry(code="C004", name="药品D", version="v1", effective_date="2026-01-01", status="active"),  # added
        ]
        service = VersionSnapshotService()
        result = service.compute_incremental_snapshot(old_entries, new_entries)

        assert result.added_count == 1
        assert result.removed_count == 1
        assert result.modified_count == 1

    def test_incremental_snapshot_dataclass(self):
        """IncrementalSnapshot dataclass fields are accessible."""
        entries = [
            CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
        ]
        incr = IncrementalSnapshot(
            added_entries=entries,
            removed_entries=[],
            modified_entries=[],
            added_count=1,
            removed_count=0,
            modified_count=0,
        )
        assert incr.added_count == 1
        assert len(incr.added_entries) == 1
        assert incr.removed_count == 0


class TestShouldTakeSnapshot:
    """Test snapshot decision logic."""

    def test_should_take_on_first_snapshot(self):
        """Should take snapshot when no previous snapshot exists."""
        service = VersionSnapshotService()
        new_entries = [
            CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
        ]
        assert service.should_take_snapshot(new_entries, None) is True

    def test_should_not_take_on_empty_entries(self):
        """Should not take snapshot for empty entries."""
        service = VersionSnapshotService()
        last = CatalogSnapshot(
            snapshot_id="snap1",
            version="v1",
            entries=[CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active")],
            created_at=datetime.utcnow().isoformat(),
            entry_count=1,
        )
        assert service.should_take_snapshot([], last) is False

    def test_should_take_when_change_ratio_exceeds_threshold(self):
        """Should take snapshot when change ratio >= threshold."""
        with patch("drift_gateway.core.storage.get_db_path", return_value=Path(":memory:")):
            service = VersionSnapshotService()
            old_entries = [
                CatalogEntry(code=f"C{i:03d}", name=f"药品{i}", version="v1", effective_date="2026-01-01", status="active")
                for i in range(100)
            ]
            new_entries = [
                CatalogEntry(code=f"C{i:03d}", name=f"药品{i}", version="v1", effective_date="2026-01-01", status="active")
                for i in range(100)
            ]
            # 10% changed -> should exceed default 5% threshold
            for i in range(10):
                new_entries[i].version = f"v{i+2}"
            last = CatalogSnapshot(
                snapshot_id="snap1", version="v1", entries=old_entries,
                created_at=datetime.utcnow().isoformat(), entry_count=100,
            )
            assert service.should_take_snapshot(new_entries, last) is True

    def test_should_not_take_when_change_ratio_below_threshold(self):
        """Should not take snapshot when change ratio < threshold."""
        with patch("drift_gateway.core.storage.get_db_path", return_value=Path(":memory:")):
            service = VersionSnapshotService()
            old_entries = [
                CatalogEntry(code=f"C{i:03d}", name=f"药品{i}", version="v1", effective_date="2026-01-01", status="active")
                for i in range(100)
            ]
            new_entries = [
                CatalogEntry(code=f"C{i:03d}", name=f"药品{i}", version="v1", effective_date="2026-01-01", status="active")
                for i in range(100)
            ]
            # only 1% changed -> below 5% threshold
            new_entries[0].version = "v2"
            last = CatalogSnapshot(
                snapshot_id="snap1", version="v1", entries=old_entries,
                created_at=datetime.utcnow().isoformat(), entry_count=100,
            )
            assert service.should_take_snapshot(new_entries, last) is False


class TestSnapshotHistory:
    """Test snapshot history retrieval."""

    def test_get_snapshot_history_returns_list(self):
        """get_snapshot_history returns a list (may be empty)."""
        service = VersionSnapshotService()
        history = service.get_snapshot_history(code="NONEXISTENT", limit=10)
        assert isinstance(history, list)


class TestPruneOldSnapshots:
    """Test snapshot pruning."""

    def test_prune_returns_integer_count(self):
        """prune_old_snapshots returns an integer count of deleted rows."""
        service = VersionSnapshotService()
        deleted = service.prune_old_snapshots(retention_days=365)
        assert isinstance(deleted, int)
        assert deleted >= 0


class TestSaveIncremental:
    """Test incremental snapshot saving."""

    def test_save_incremental_returns_bool(self):
        """save_incremental returns True on success."""
        service = VersionSnapshotService()
        incr = IncrementalSnapshot(
            added_entries=[
                CatalogEntry(code="C001", name="药品A", version="v1", effective_date="2026-01-01", status="active"),
            ],
            removed_entries=[],
            modified_entries=[],
            added_count=1,
            removed_count=0,
            modified_count=0,
        )
        result = service.save_incremental("snap-test-001", incr)
        assert result is True