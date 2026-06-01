"""M2: Version Snapshot Storage Layer - SQLite persistence for catalog snapshots and lineage tracking."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, date
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict

from ..models.schemas import (
    CatalogEntry,
    HisDrugEntry,
    LisMappingEntry,
    DriftRecord,
    LineageNode,
    AuditEntry,
    AlignmentReport,
    AlertRecord,
)


def _get_service() -> "VersionSnapshotService":
    """Get a VersionSnapshotService instance for standalone functions."""
    return VersionSnapshotService()


def save_catalog_snapshot(entries: List[CatalogEntry], version: str) -> str:
    """Standalone function to save a catalog snapshot."""
    return _get_service().save_catalog_snapshot(entries, version)


def save_his_snapshot(entries: List[HisDrugEntry], snapshot_id: str) -> str:
    """Standalone function to save a HIS snapshot."""
    return _get_service().save_his_snapshot(entries, snapshot_id)


def save_lis_snapshot(entries: List[LisMappingEntry], snapshot_id: str) -> str:
    """Standalone function to save a LIS snapshot."""
    return _get_service().save_lis_snapshot(entries, snapshot_id)


def get_latest_catalog_snapshot() -> Optional[Dict[str, Any]]:
    """Standalone function to get the latest catalog snapshot as dict."""
    snapshot = _get_service().get_latest_catalog_snapshot()
    if snapshot is None:
        return None
    return {
        "snapshot_id": snapshot.snapshot_id,
        "version": snapshot.version,
        "entries": [e.model_dump(mode='json') for e in snapshot.entries],
        "created_at": snapshot.created_at,
        "entry_count": snapshot.entry_count,
    }


def get_catalog_snapshot_by_version(version: str) -> Optional[Dict[str, Any]]:
    """Standalone function to get catalog snapshot by version as dict."""
    snapshot = _get_service().get_catalog_snapshot_by_version(version)
    if snapshot is None:
        return None
    return {
        "snapshot_id": snapshot.snapshot_id,
        "version": snapshot.version,
        "entries": [e.model_dump(mode='json') for e in snapshot.entries],
        "created_at": snapshot.created_at,
        "entry_count": snapshot.entry_count,
    }


def query_lineage(code: str) -> List[LineageNode]:
    """Standalone function to query lineage nodes."""
    return _get_service().query_lineage(code)


def save_audit_entry(entry: AuditEntry) -> str:
    """Standalone function to save audit entry."""
    return _get_service().save_audit_entry(entry)


def get_db_path() -> Path:
    """Get the database path from config or default."""
    from ..config import CONFIG
    db_path = getattr(CONFIG, 'DB_PATH', None)
    if db_path:
        return Path(db_path)
    return Path("data/drift_gateway.db")


def init_db(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Initialize the database schema.

    Creates tables: catalog_snapshots, his_snapshots, lis_snapshots,
    drift_events, lineage_nodes, audit_log.
    """
    if db_path is None:
        db_path = get_db_path()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row

    cursor = conn.cursor()

    # Catalog snapshots table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS catalog_snapshots (
            snapshot_id TEXT PRIMARY KEY,
            version TEXT NOT NULL,
            entries_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            entry_count INTEGER NOT NULL
        )
    """)

    # HIS snapshots table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS his_snapshots (
            his_snapshot_id TEXT PRIMARY KEY,
            snapshot_id TEXT NOT NULL,
            entries_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            entry_count INTEGER NOT NULL,
            department TEXT,
            FOREIGN KEY (snapshot_id) REFERENCES catalog_snapshots(snapshot_id)
        )
    """)

    # LIS snapshots table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lis_snapshots (
            lis_snapshot_id TEXT PRIMARY KEY,
            snapshot_id TEXT NOT NULL,
            entries_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            entry_count INTEGER NOT NULL,
            FOREIGN KEY (snapshot_id) REFERENCES catalog_snapshots(snapshot_id)
        )
    """)

    # Drift events table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS drift_events (
            event_id TEXT PRIMARY KEY,
            snapshot_id TEXT NOT NULL,
            drift_type TEXT NOT NULL,
            code TEXT NOT NULL,
            his_value TEXT,
            catalog_value TEXT,
            level TEXT NOT NULL,
            detected_at TEXT NOT NULL,
            acknowledged INTEGER DEFAULT 0,
            FOREIGN KEY (snapshot_id) REFERENCES catalog_snapshots(snapshot_id)
        )
    """)

    # Lineage nodes table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lineage_nodes (
            node_id TEXT PRIMARY KEY,
            code TEXT NOT NULL,
            version TEXT NOT NULL,
            source TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            parent_node_id TEXT,
            metadata_json TEXT,
            FOREIGN KEY (parent_node_id) REFERENCES lineage_nodes(node_id)
        )
    """)

    # Audit log table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            entry_id TEXT PRIMARY KEY,
            operation TEXT NOT NULL,
            code TEXT,
            version TEXT,
            operator TEXT,
            timestamp TEXT NOT NULL,
            ip_address TEXT,
            details_json TEXT
        )
    """)

    # Create indexes for performance optimization
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_catalog_code ON catalog_snapshots(snapshot_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_catalog_version ON catalog_snapshots(version)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_time ON catalog_snapshots(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lineage_code ON lineage_nodes(code)")

    conn.commit()
    return conn


@dataclass
class CatalogSnapshot:
    """Represents a catalog snapshot with metadata."""
    snapshot_id: str
    version: str
    entries: List[CatalogEntry]
    created_at: str
    entry_count: int

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "CatalogSnapshot":
        """Create from database row."""
        entries_json = row["entries_json"]
        entries = [CatalogEntry(**e) for e in json.loads(entries_json)]
        return cls(
            snapshot_id=row["snapshot_id"],
            version=row["version"],
            entries=entries,
            created_at=row["created_at"],
            entry_count=row["entry_count"],
        )


@dataclass
class IncrementalSnapshot:
    """Represents incremental changes between two snapshot entry lists."""
    added_entries: List[CatalogEntry]
    removed_entries: List[CatalogEntry]
    modified_entries: List[CatalogEntry]
    added_count: int
    removed_count: int
    modified_count: int


class VersionSnapshotService:
    """Service for managing version snapshots and lineage tracking."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or get_db_path()
        self._ensure_db_initialized()

    def _get_conn(self) -> sqlite3.Connection:
        """Get a database connection."""
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_db_initialized(self):
        """Ensure database is initialized."""
        init_db(self.db_path)

    def save_catalog_snapshot(
        self, entries: List[CatalogEntry], version: str
    ) -> str:
        """Save a catalog snapshot and return its snapshot_id."""
        import uuid
        from datetime import datetime as dt

        snapshot_id = str(uuid.uuid4())
        entries_json = json.dumps([e.model_dump(mode='json') for e in entries])
        created_at_dt = dt.utcnow()
        created_at = created_at_dt.isoformat()

        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO catalog_snapshots (snapshot_id, version, entries_json, created_at, entry_count)
            VALUES (?, ?, ?, ?, ?)
            """,
            (snapshot_id, version, entries_json, created_at, len(entries)),
        )
        # Create lineage root nodes for each entry in batch
        lineage_data = []
        for entry in entries:
            lineage_data.append((
                str(uuid.uuid4()), entry.code, entry.version, "catalog",
                created_at, None, None
            ))
        cursor.executemany(
            "INSERT INTO lineage_nodes (node_id, code, version, source, timestamp, parent_node_id, metadata_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            lineage_data
        )
        conn.commit()
        conn.close()

        return snapshot_id

    def save_his_snapshot(
        self, entries: List[HisDrugEntry], snapshot_id: str
    ) -> str:
        """Save a HIS snapshot and return its his_snapshot_id."""
        import uuid
        from datetime import datetime as dt

        his_snapshot_id = str(uuid.uuid4())
        entries_json = json.dumps([e.model_dump(mode='json') for e in entries])
        created_at = dt.utcnow().isoformat()

        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO his_snapshots (his_snapshot_id, snapshot_id, entries_json, created_at, entry_count)
            VALUES (?, ?, ?, ?, ?)
            """,
            (his_snapshot_id, snapshot_id, entries_json, created_at, len(entries)),
        )
        conn.commit()
        conn.close()

        return his_snapshot_id

    def save_lis_snapshot(
        self, entries: List[LisMappingEntry], snapshot_id: str
    ) -> str:
        """Save a LIS snapshot and return its lis_snapshot_id."""
        import uuid
        from datetime import datetime as dt

        lis_snapshot_id = str(uuid.uuid4())
        entries_json = json.dumps([e.model_dump(mode='json') for e in entries])
        created_at = dt.utcnow().isoformat()

        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO lis_snapshots (lis_snapshot_id, snapshot_id, entries_json, created_at, entry_count)
            VALUES (?, ?, ?, ?, ?)
            """,
            (lis_snapshot_id, snapshot_id, entries_json, created_at, len(entries)),
        )
        conn.commit()
        conn.close()

        return lis_snapshot_id

    def get_latest_catalog_snapshot(self) -> Optional[CatalogSnapshot]:
        """Get the most recent catalog snapshot."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM catalog_snapshots
            ORDER BY created_at DESC LIMIT 1
            """
        )
        row = cursor.fetchone()
        conn.close()

        if row is None:
            return None
        return CatalogSnapshot.from_row(row)

    def get_catalog_snapshot_by_version(
        self, version: str
    ) -> Optional[CatalogSnapshot]:
        """Get a catalog snapshot by version string."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM catalog_snapshots WHERE version = ?",
            (version,)
        )
        row = cursor.fetchone()
        conn.close()

        if row is None:
            return None
        return CatalogSnapshot.from_row(row)

    def query_lineage(self, code: str, limit: int = 1000) -> List[LineageNode]:
        """Query the version lineage chain for a given code."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM lineage_nodes
            WHERE code = ?
            ORDER BY timestamp ASC
            LIMIT ?
            """,
            (code, limit)
        )
        rows = cursor.fetchall()
        conn.close()

        lineage_nodes = []
        for row in rows:
            lineage_nodes.append(LineageNode(
                node_id=row["node_id"],
                code=row["code"],
                version=row["version"],
                source=row["source"],
                timestamp=row["timestamp"],
                parent_node_id=row["parent_node_id"],
            ))

        return lineage_nodes

    def add_lineage_node(self, node: LineageNode) -> str:
        """Add a lineage node and return its node_id."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO lineage_nodes (node_id, code, version, source, timestamp, parent_node_id, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                node.node_id,
                node.code,
                node.version,
                node.source,
                node.timestamp if isinstance(node.timestamp, str) else node.timestamp.isoformat(),
                node.parent_node_id,
                None,
            ),
        )
        conn.commit()
        conn.close()

        return node.node_id

    def save_audit_entry(self, entry: AuditEntry) -> str:
        """Save an audit entry and return its entry_id."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO audit_log (entry_id, operation, code, version, operator, timestamp, ip_address, details_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.entry_id,
                entry.operation,
                entry.code,
                entry.version,
                entry.operator,
                entry.timestamp,
                entry.ip_address,
                json.dumps(entry.details) if hasattr(entry, 'details') and entry.details else None,
            ),
        )
        conn.commit()
        conn.close()

        return entry.entry_id

    def save_drift_event(self, drift: DriftRecord, snapshot_id: str) -> str:
        """Save a drift event and return its event_id."""
        import uuid

        event_id = str(uuid.uuid4())
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO drift_events
            (event_id, snapshot_id, drift_type, code, his_value, catalog_value, level, detected_at, acknowledged)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                snapshot_id,
                drift.drift_type,
                drift.code,
                drift.his_value,
                drift.catalog_value,
                drift.level,
                drift.detected_at,
                0,
            ),
        )
        conn.commit()
        conn.close()

        return event_id

    def should_take_snapshot(self, new_entries: List[CatalogEntry], last_snapshot: Optional[CatalogSnapshot]) -> bool:
        """Determine whether a new snapshot should be taken based on changes."""
        if last_snapshot is None:
            return True
        if not new_entries:
            return False

        old_map = {e.code: e for e in last_snapshot.entries}
        changed_count = 0
        for entry in new_entries:
            if entry.code not in old_map:
                changed_count += 1
            else:
                old_entry = old_map[entry.code]
                if (old_entry.version != entry.version or
                    old_entry.name != entry.name or
                    old_entry.status != entry.status):
                    changed_count += 1

        change_ratio = changed_count / max(len(new_entries), 1)
        from ..config import CONFIG
        threshold = getattr(CONFIG, 'DRIFT_THRESHOLD', 0.05)
        return change_ratio >= threshold

    def compute_incremental_snapshot(
        self, old_entries: List[CatalogEntry], new_entries: List[CatalogEntry]
    ) -> "IncrementalSnapshot":
        """Compute incremental changes between two snapshot entry lists."""
        old_map = {e.code: e for e in old_entries}
        new_map = {e.code: e for e in new_entries}

        added = [e for e in new_entries if e.code not in old_map]
        removed = [e for e in old_entries if e.code not in new_map]
        modified = [
            e for e in new_entries
            if e.code in old_map and (
                old_map[e.code].version != e.version or
                old_map[e.code].name != e.name or
                old_map[e.code].status != e.status
            )
        ]

        return IncrementalSnapshot(
            added_entries=added,
            removed_entries=removed,
            modified_entries=modified,
            added_count=len(added),
            removed_count=len(removed),
            modified_count=len(modified),
        )

    def save_incremental(
        self, snapshot_id: str, incremental: "IncrementalSnapshot"
    ) -> bool:
        """Save incremental snapshot metadata alongside full snapshot."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT OR IGNORE INTO catalog_snapshots (snapshot_id, version, entries_json, created_at, entry_count)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                f"incremental-{snapshot_id}",
                json.dumps({
                    "added": [e.model_dump(mode='json') for e in incremental.added_entries],
                    "removed": [e.model_dump(mode='json') for e in incremental.removed_entries],
                    "modified": [e.model_dump(mode='json') for e in incremental.modified_entries],
                }),
                datetime.utcnow().isoformat(),
                incremental.added_count + incremental.modified_count,
            ),
        )
        conn.commit()
        conn.close()
        return True

    def get_snapshot_history(self, code: str, limit: int = 10) -> List[CatalogSnapshot]:
        """Get snapshot history for a given code across versions."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM catalog_snapshots
            WHERE entries_json LIKE ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (f'%"{code}"%', limit),
        )
        rows = cursor.fetchall()
        conn.close()

        snapshots = []
        for row in rows:
            try:
                snapshots.append(CatalogSnapshot.from_row(row))
            except Exception:
                continue
        return snapshots

    def prune_old_snapshots(self, retention_days: int) -> int:
        """Delete snapshots older than retention_days and return count of deleted."""
        from datetime import timedelta
        cutoff = (datetime.utcnow() - timedelta(days=retention_days)).isoformat()
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM catalog_snapshots WHERE created_at < ?",
            (cutoff,)
        )
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        return deleted

    def get_all_drift_events(self) -> List[Dict[str, Any]]:
        """Get all drift events."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM drift_events ORDER BY detected_at DESC")
        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    def get_drift_events_by_level(
        self, level: str
    ) -> List[Dict[str, Any]]:
        """Get drift events filtered by level."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM drift_events WHERE level = ? ORDER BY detected_at DESC",
            (level,)
        )
        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    def get_drift_event_by_code(self, code: str) -> List[Dict[str, Any]]:
        """Get drift events for a specific code."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM drift_events WHERE code = ? ORDER BY detected_at DESC",
            (code,)
        )
        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    def acknowledge_drift_event(self, event_id: str) -> None:
        """Mark a drift event as acknowledged."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE drift_events SET acknowledged = 1 WHERE event_id = ?",
            (event_id,)
        )
        conn.commit()
        conn.close()

    def create_alignment_report(self) -> AlignmentReport:
        """Generate an alignment report from current state."""
        import uuid

        latest = self.get_latest_catalog_snapshot()
        drift_events = self.get_all_drift_events()

        summary = {
            "total_catalog_entries": latest.entry_count if latest else 0,
            "total_drift_events": len(drift_events),
            "critical_count": len([e for e in drift_events if e.get("level") == "critical"]),
            "warning_count": len([e for e in drift_events if e.get("level") == "warning"]),
            "info_count": len([e for e in drift_events if e.get("level") == "info"]),
            "acknowledged_count": len([e for e in drift_events if e.get("acknowledged") == 1]),
        }

        drift_records = []
        for event in drift_events:
            drift_records.append(DriftRecord(
                drift_type=event["drift_type"],
                code=event["code"],
                his_value=event["his_value"],
                catalog_value=event["catalog_value"],
                level=event["level"],
                detected_at=event["detected_at"],
            ))

        return AlignmentReport(
            report_id=str(uuid.uuid4()),
            generated_at=datetime.utcnow().isoformat(),
            total_codes=latest.entry_count if latest else 0,
            drift_count=len(drift_events),
            drift_records=drift_records,
            summary=summary,
        )


# Standalone helper functions for API routes compatibility
def get_db_path() -> Path:
    """Get the database path from config or default."""
    from ..config import CONFIG
    db_path = getattr(CONFIG, 'DB_PATH', None)
    if db_path:
        return Path(db_path)
    return Path("data/drift_gateway.db")


def get_all_drift_counts() -> Dict[str, int]:
    """Get summary counts of drift events for metrics endpoint."""
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) as total FROM drift_events")
    total_row = cursor.fetchone()
    drift_count = total_row["total"] if total_row else 0

    cursor.execute("SELECT COUNT(*) as total FROM drift_events WHERE acknowledged = 0")
    unack_row = cursor.fetchone()
    alert_count = unack_row["total"] if unack_row else 0

    conn.close()
    return {"drift_count": drift_count, "alert_count": alert_count}


def get_drift_records(filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Get drift records with optional filters."""
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    query = "SELECT * FROM drift_events WHERE 1=1"
    params = []
    if filters:
        if filters.get("level"):
            query += " AND level = ?"
            params.append(filters["level"])
        if filters.get("start_date"):
            query += " AND detected_at >= ?"
            params.append(filters["start_date"])
        if filters.get("end_date"):
            query += " AND detected_at <= ?"
            params.append(filters["end_date"])

    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_drift_by_code(code: str) -> Optional[Dict[str, Any]]:
    """Get drift record by code."""
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM drift_events WHERE code = ? ORDER BY detected_at DESC LIMIT 1", (code,))
    row = cursor.fetchone()
    conn.close()

    return dict(row) if row else None


def get_latest_report() -> Optional[Dict[str, Any]]:
    """Get the latest alignment report."""
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM drift_events ORDER BY detected_at DESC")
    rows = cursor.fetchall()
    drift_events = [dict(row) for row in rows]

    cursor.execute("SELECT * FROM catalog_snapshots ORDER BY created_at DESC LIMIT 1")
    snapshot_row = cursor.fetchone()

    conn.close()

    if not snapshot_row:
        return None

    summary = {
        "total_catalog_entries": snapshot_row["entry_count"],
        "total_drift_events": len(drift_events),
        "critical_count": len([e for e in drift_events if e.get("level") == "critical"]),
        "warning_count": len([e for e in drift_events if e.get("level") == "warning"]),
        "info_count": len([e for e in drift_events if e.get("level") == "info"]),
    }

    import uuid
    return {
        "report_id": str(uuid.uuid4()),
        "generated_at": datetime.utcnow().isoformat(),
        "total_codes": snapshot_row["entry_count"],
        "drift_count": len(drift_events),
        "summary": summary,
    }


def get_report_by_snapshot_id(snapshot_id: str) -> Optional[Dict[str, Any]]:
    """Get report for a specific snapshot."""
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM catalog_snapshots WHERE snapshot_id = ?", (snapshot_id,))
    snapshot_row = cursor.fetchone()

    if not snapshot_row:
        conn.close()
        return None

    cursor.execute("SELECT * FROM drift_events WHERE snapshot_id = ?", (snapshot_id,))
    drift_rows = cursor.fetchall()
    drift_events = [dict(row) for row in drift_rows]
    conn.close()

    summary = {
        "total_catalog_entries": snapshot_row["entry_count"],
        "total_drift_events": len(drift_events),
        "critical_count": len([e for e in drift_events if e.get("level") == "critical"]),
        "warning_count": len([e for e in drift_events if e.get("level") == "warning"]),
        "info_count": len([e for e in drift_events if e.get("level") == "info"]),
    }

    import uuid
    return {
        "report_id": str(uuid.uuid4()),
        "generated_at": snapshot_row["created_at"],
        "snapshot_id": snapshot_id,
        "total_codes": snapshot_row["entry_count"],
        "drift_count": len(drift_events),
        "summary": summary,
    }