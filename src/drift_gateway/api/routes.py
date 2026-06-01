"""FastAPI routes for drift-gateway."""
import logging
import uuid
from datetime import datetime, date
from pathlib import Path
from typing import Optional, List
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Depends, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..config import CONFIG
from ..core.intake import IntakeCoordinator, IntakeParseError
from ..core.storage import (
    init_db,
    get_db_path,
    VersionSnapshotService,
    save_catalog_snapshot,
    save_his_snapshot,
    save_lis_snapshot,
    get_latest_catalog_snapshot,
    get_catalog_snapshot_by_version,
    query_lineage,
    save_audit_entry,
)
from ..core.detector import DriftDetector, DriftMonitor
from ..models.schemas import (
    CatalogEntry,
    HisDrugEntry,
    LisMappingEntry,
    DriftRecord,
    LineageNode,
    AlignmentReport,
    AlertRecord,
    AuditEntry,
    PaginatedResult,
)

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","module":"%(name)s","message":"%(message)s"}',
)
logger = logging.getLogger("drift_gateway.api")


# Pydantic models for request/response
class IntakeRequest(BaseModel):
    catalog_path: Optional[str] = None
    his_snapshot_path: Optional[str] = None
    lis_mapping_path: Optional[str] = None


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: Optional[dict] = None
    request_id: Optional[str] = None


# Global instances
_intake_coordinator: Optional[IntakeCoordinator] = None
_drift_detector: Optional[DriftDetector] = None
_drift_monitor: Optional[DriftMonitor] = None
_start_time: datetime = datetime.now()
_db_initialized: bool = False


def get_version() -> str:
    """Get version from package or default."""
    try:
        from drift_gateway import __version__
        return __version__
    except ImportError:
        return "0.1.0"


def verify_api_key(x_api_key: Optional[str] = Header(None)) -> str:
    """Validate API key from header."""
    if not CONFIG.API_KEY:
        # API key not configured - require valid key to be present
        if x_api_key is None:
            raise HTTPException(
                status_code=401,
                detail="Missing X-API-Key header",
            )
        raise HTTPException(
            status_code=403,
            detail="API key not configured on server",
        )
    if x_api_key is None:
        raise HTTPException(
            status_code=401,
            detail="Missing X-API-Key header",
        )
    if x_api_key != CONFIG.API_KEY:
        raise HTTPException(
            status_code=403,
            detail="Invalid API key",
        )
    return x_api_key


def init_services():
    """Initialize global services."""
    global _intake_coordinator, _drift_detector, _drift_monitor, _db_initialized
    if not _db_initialized:
        try:
            init_db()
            _db_initialized = True
            logger.info("Database initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")
            _db_initialized = False
    _intake_coordinator = IntakeCoordinator()
    _drift_detector = DriftDetector()
    _drift_monitor = DriftMonitor(_drift_detector)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup/shutdown."""
    init_services()
    logger.info("drift-gateway API started")
    yield
    if _drift_monitor:
        _drift_monitor.stop_watcher()
    logger.info("drift-gateway API shutdown")


app = FastAPI(
    title="drift-gateway",
    description="医保编码版本漂移治理网关 — 目录版本追踪与结算一致性校验",
    version=get_version(),
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    """Health check endpoint."""
    uptime_seconds = (datetime.now() - _start_time).total_seconds()
    db_connected = False
    last_intake = None

    try:
        db_path = get_db_path()
        if db_path.exists():
            db_connected = True
    except Exception:
        db_connected = False

    return {
        "status": "ok",
        "timestamp": datetime.now().isoformat(),
        "version": get_version(),
        "uptime_seconds": round(uptime_seconds, 2),
        "dependencies": {
            "db_connected": db_connected,
            "data_dir_writable": Path("data").exists() and os.access("data", os.W_OK),
        } if True else {},
    }


@app.get("/ready")
async def ready():
    """Readiness check endpoint."""
    db_connected = False
    last_intake = None

    try:
        db_path = get_db_path()
        if db_path.exists():
            db_connected = True
            snapshot = get_latest_catalog_snapshot()
            if snapshot:
                last_intake = snapshot.get("timestamp") if isinstance(snapshot, dict) else str(snapshot)
    except Exception as e:
        logger.warning(f"Ready check failed: {e}")

    ready = db_connected
    return {
        "ready": ready,
        "db_connected": db_connected,
        "last_intake": last_intake,
    }


@app.get("/metrics")
async def metrics():
    """Metrics endpoint."""
    try:
        from ..core.storage import get_all_drift_counts
        drift_count = 0
        alert_count = 0
        try:
            counts = get_all_drift_counts()
            drift_count = counts.get("drift_count", 0)
            alert_count = counts.get("alert_count", 0)
        except Exception:
            pass

        return {
            "total_codes": 0,
            "drift_count": drift_count,
            "alert_count": alert_count,
        }
    except Exception as e:
        logger.error(f"Metrics error: {e}")
        return {
            "total_codes": 0,
            "drift_count": 0,
            "alert_count": 0,
            "error": str(e),
        }


@app.post("/intake")
async def intake(
    request: IntakeRequest,
    api_key: str = Depends(verify_api_key),
):
    """Trigger data intake from catalog/HIS/LIS files."""
    request_id = str(uuid.uuid4())
    logger.info(f"[/intake] request_id={request_id}", extra={"request_id": request_id})

    try:
        catalog_path = Path(request.catalog_path) if request.catalog_path else None
        his_snapshot_path = Path(request.his_snapshot_path) if request.his_snapshot_path else None
        lis_mapping_path = Path(request.lis_mapping_path) if request.lis_mapping_path else None

        if not any([catalog_path, his_snapshot_path, lis_mapping_path]):
            raise HTTPException(status_code=400, detail="At least one path must be provided")

        result = _intake_coordinator.intake(
            catalog_path=catalog_path,
            his_snapshot_path=his_snapshot_path,
            lis_mapping_path=lis_mapping_path,
        )

        if result.parse_errors:
            logger.warning(f"[/intake] parse errors: {result.parse_errors}")

        if result.catalog_entries:
            snapshot_id = save_catalog_snapshot(result.catalog_entries, "intake")
            logger.info(f"[/intake] saved catalog snapshot: {snapshot_id}")

        if result.his_entries:
            his_snapshot_id = save_his_snapshot(result.his_entries, "intake")
            logger.info(f"[/intake] saved HIS snapshot: {his_snapshot_id}")

        if result.lis_entries:
            lis_snapshot_id = save_lis_snapshot(result.lis_entries, "intake")
            logger.info(f"[/intake] saved LIS snapshot: {lis_snapshot_id}")

        audit_entry = AuditEntry(
            entry_id=request_id,
            operation="intake",
            code="system",
            version="intake",
            operator="api",
            timestamp=datetime.now(),
            details={"catalog_count": len(result.catalog_entries),
                     "his_count": len(result.his_entries),
                     "lis_count": len(result.lis_entries)},
        )
        save_audit_entry(audit_entry)

        return {
            "request_id": request_id,
            "status": "success",
            "catalog_entries": len(result.catalog_entries),
            "his_entries": len(result.his_entries),
            "lis_entries": len(result.lis_entries),
            "parse_errors": result.parse_errors,
        }
    except IntakeParseError as e:
        logger.error(f"[/intake] parse error: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"[/intake] error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def paginate(items: list, page: int, page_size: int) -> PaginatedResult:
    """Paginate a list of items.

    Args:
        items: Full list of items to paginate
        page: Current page number (1-indexed)
        page_size: Number of items per page

    Returns:
        PaginatedResult with total, page, page_size, total_pages, and items
    """
    total = len(items)
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size
    page_items = items[start:end]
    return PaginatedResult(
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        items=page_items,
    )


def sort_drifts(drifts: list, sort_by: str, reverse: bool = True) -> list:
    """Sort drift records by specified field.

    Args:
        drifts: List of drift records to sort
        sort_by: Field to sort by (detected_at|code|level|drift_type)
        reverse: If True, sort descending; if False, sort ascending
                For 'code' field, defaults to ascending (reverse=False)
    """
    sort_fields = {
        "detected_at": lambda x: x.get("detected_at", ""),
        "code": lambda x: x.get("code", ""),
        "level": lambda x: x.get("level", ""),
        "drift_type": lambda x: x.get("drift_type", ""),
    }
    sort_key = sort_fields.get(sort_by, sort_fields["detected_at"])
    # For code sorting, default to ascending order (natural for codes)
    if sort_by == "code":
        reverse = False
    return sorted(drifts, key=sort_key, reverse=reverse)


@app.get("/drift")
async def get_drift(
    level: Optional[str] = Query(None, description="Filter by level: critical|warning|info"),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page"),
    sort_by: str = Query("detected_at", description="Sort field: detected_at|code|level|drift_type"),
    api_key: str = Depends(verify_api_key),
):
    """Get drift records with optional filtering and pagination."""
    try:
        from ..core.storage import get_drift_records

        filters = {}
        if level:
            if level not in ("critical", "warning", "info"):
                raise HTTPException(status_code=400, detail="level must be critical|warning|info")
            filters["level"] = level
        if start_date:
            filters["start_date"] = start_date
        if end_date:
            filters["end_date"] = end_date

        all_drifts = get_drift_records(filters=filters)

        if sort_by not in ("detected_at", "code", "level", "drift_type"):
            sort_by = "detected_at"
        sorted_drifts = sort_drifts(all_drifts, sort_by, reverse=True)

        paginated_result = paginate(sorted_drifts, page, page_size)
        return paginated_result.model_dump()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[/drift] error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/drift/{code}")
async def get_drift_detail(
    code: str,
    api_key: str = Depends(verify_api_key),
):
    """Get drift details for a specific code."""
    try:
        from ..core.storage import get_drift_by_code
        drift = get_drift_by_code(code)
        if not drift:
            raise HTTPException(status_code=404, detail=f"No drift record found for code: {code}")
        return drift
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[/drift/{code}] error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/report")
async def get_report(
    snapshot_id: Optional[str] = None,
    include_details: bool = Query(False),
    api_key: str = Depends(verify_api_key),
):
    """Get alignment status report."""
    try:
        from ..core.storage import get_latest_report, get_report_by_snapshot_id

        if snapshot_id:
            report = get_report_by_snapshot_id(snapshot_id)
        else:
            report = get_latest_report()

        if not report:
            return {
                "report_id": None,
                "generated_at": datetime.now().isoformat(),
                "total_codes": 0,
                "drift_count": 0,
                "drift_records": [],
                "summary": {},
            }

        if not include_details:
            report.pop("drift_records", None)

        return report
    except Exception as e:
        logger.error(f"[/report] error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/report/html")
async def get_report_html(
    snapshot_id: Optional[str] = None,
    api_key: str = Depends(verify_api_key),
):
    """Get HTML visualization of alignment report."""
    try:
        from ..core.lineage import LineageGenerator

        if snapshot_id:
            snapshot = get_catalog_snapshot_by_version(snapshot_id)
        else:
            snapshot = get_latest_catalog_snapshot()

        if not snapshot:
            raise HTTPException(status_code=404, detail="No snapshot found")

        generator = LineageGenerator()
        nodes = []
        if isinstance(snapshot, dict) and "entries" in snapshot:
            for entry_data in snapshot["entries"]:
                node = LineageNode(
                    node_id=str(uuid.uuid4()),
                    code=entry_data.get("code", ""),
                    version=entry_data.get("version", ""),
                    source="catalog",
                    timestamp=datetime.now(),
                )
                nodes.append(node)

        html_content = generator.render_lineage_html(nodes)
        return HTMLResponse(content=html_content)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[/report/html] error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/lineage/{code}")
async def get_lineage(
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    api_key: str = Depends(verify_api_key),
):
    """Get version lineage for a specific code."""
    try:
        nodes = query_lineage(code)
        if not nodes:
            return {"code": code, "nodes": [], "message": "No lineage found"}

        result_nodes = []
        for node in nodes:
            if isinstance(node, dict):
                result_nodes.append(node)
            else:
                result_nodes.append({
                    "node_id": getattr(node, "node_id", ""),
                    "code": getattr(node, "code", ""),
                    "version": getattr(node, "version", ""),
                    "source": getattr(node, "source", ""),
                    "timestamp": str(getattr(node, "timestamp", "")),
                    "parent_node_id": getattr(node, "parent_node_id", None),
                })

        return {
            "code": code,
            "nodes": result_nodes,
            "count": len(result_nodes),
        }
    except Exception as e:
        logger.error(f"[/lineage/{code}] error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class HTMLResponse(JSONResponse):
    """HTML response content type."""
    def render(self, content: str) -> bytes:
        return content.encode("utf-8")


import os