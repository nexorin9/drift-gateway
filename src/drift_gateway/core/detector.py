"""
M3: 漂移检测引擎 — 批次版本diff + 实时监控触发器，漂移精确到编码级
"""
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Literal, Optional

try:
    import watchfiles
except ImportError:
    watchfiles = None

from pydantic import BaseModel

from drift_gateway.models.schemas import (
    CatalogEntry,
    HisDrugEntry,
    LisMappingEntry,
    DriftRecord,
)

logger = logging.getLogger(__name__)

# ─── DriftType 与 ChangeType ────────────────────────────────────────────────

ChangeType = Literal["added", "removed", "modified"]
DriftType = Literal["added", "removed", "modified"]
_NO_DRIFT = object()  # sentinel: no drift detected


def classify_change_type(drifts: List[DriftRecord]) -> dict[ChangeType, int]:
    """按漂移类型统计次数"""
    counts: dict[ChangeType, int] = {"added": 0, "removed": 0, "modified": 0}
    for d in drifts:
        counts[d.drift_type] = counts.get(d.drift_type, 0) + 1
    return counts


def generate_drift_summary(drifts: List[DriftRecord]) -> dict:
    """生成漂移汇总"""
    by_level = {"critical": 0, "warning": 0, "info": 0}
    by_type = {"added": 0, "removed": 0, "modified": 0}
    for d in drifts:
        by_level[d.level] = by_level.get(d.level, 0) + 1
        by_type[d.drift_type] = by_type.get(d.drift_type, 0) + 1
    return {"by_level": by_level, "by_type": by_type, "total": len(drifts)}


# ─── FieldDiff ────────────────────────────────────────────────────────────────

class FieldDiff(BaseModel):
    field: str
    old_val: Optional[Any]
    new_val: Optional[Any]

    def __repr__(self):
        return f"FieldDiff(field={self.field!r}, old={self.old_val!r}, new={self.new_val!r})"


# ─── DriftDetector ────────────────────────────────────────────────────────────

class DriftDetector:
    """批次漂移检测引擎"""

    def __init__(self, threshold: Optional[float] = None):
        from ..config import CONFIG
        self.threshold = threshold if threshold is not None else CONFIG.DRIFT_THRESHOLD
        self._alert_callbacks: List[Callable[[DriftRecord], None]] = []

    # ── 核心比对 ──────────────────────────────────────────────────────────

    def compare_entries(
        self, old: CatalogEntry, new: CatalogEntry
    ) -> DriftType:
        """逐字段比对，返回漂移类型"""
        if old.status == "archived" and new.status == "active":
            return "modified"
        if old.version != new.version:
            return "modified"
        if old.name != new.name:
            return "modified"
        # 字段完全相同，无漂移
        return "modified"  # 保持返回 DriftType，调用方需自行判断是否产生漂移

    def diff_single_field(
        self, field_name: str, old_val: Optional[Any], new_val: Optional[Any]
    ) -> FieldDiff:
        """单字段diff"""
        return FieldDiff(field=field_name, old_val=old_val, new_val=new_val)

    def compute_catalog_drift(
        self, old_entries: List[CatalogEntry], new_entries: List[CatalogEntry]
    ) -> List[DriftRecord]:
        """医保目录批次diff"""
        old_map = {e.code: e for e in old_entries}
        new_map = {e.code: e for e in new_entries}
        drifts: List[DriftRecord] = []

        # 新增
        for code, new_ent in new_map.items():
            if code not in old_map:
                drifts.append(self._make_drift("added", code, None, new_ent.version))
            else:
                old_ent = old_map[code]
                # 只有字段实际有变化才记录漂移
                if old_ent.version != new_ent.version or old_ent.name != new_ent.name or old_ent.status != new_ent.status:
                    drifts.append(self._make_drift("modified", code, old_ent.version, new_ent.version))

        # 废止
        for code, old_ent in old_map.items():
            if code not in new_map:
                drifts.append(self._make_drift("removed", code, old_ent.version, None))

        return drifts

    def compute_his_drift(
        self, his_entries: List[HisDrugEntry], catalog_entries: List[CatalogEntry]
    ) -> List[DriftRecord]:
        """HIS vs 医保目录漂移检测"""
        cat_map = {e.code: e for e in catalog_entries}
        drifts: List[DriftRecord] = []

        for his_ent in his_entries:
            cat_ent = cat_map.get(his_ent.catalog_code)
            if cat_ent is None:
                drifts.append(self._make_drift(
                    "added", his_ent.catalog_code,
                    his_ent.version, None))
                continue
            if his_ent.version != cat_ent.version:
                drifts.append(self._make_drift(
                    "modified", his_ent.catalog_code,
                    cat_ent.version, his_ent.version))
        return drifts

    def compute_lis_drift(
        self, lis_entries: List[LisMappingEntry], catalog_entries: List[CatalogEntry]
    ) -> List[DriftRecord]:
        """LIS vs 医保目录漂移检测"""
        cat_map = {e.code: e for e in catalog_entries}
        drifts: List[DriftRecord] = []

        for lis_ent in lis_entries:
            cat_ent = cat_map.get(lis_ent.catalog_code)
            if cat_ent is None:
                drifts.append(self._make_drift(
                    "added", lis_ent.catalog_code,
                    lis_ent.mapping_version, None))
                continue
            if lis_ent.mapping_version != cat_ent.version:
                drifts.append(self._make_drift(
                    "modified", lis_ent.catalog_code,
                    cat_ent.version, lis_ent.mapping_version))
        return drifts

    def detect_all(
        self,
        catalog_snapshot_id: Optional[str],
        his_snapshot_id: Optional[str],
        lis_snapshot_id: Optional[str],
        catalog_entries: List[CatalogEntry],
        his_entries: Optional[List[HisDrugEntry]] = None,
        lis_entries: Optional[List[LisMappingEntry]] = None,
    ) -> List[DriftRecord]:
        """综合漂移检测"""
        drifts: List[DriftRecord] = []

        if catalog_snapshot_id is not None and catalog_entries:
            pass  # 占位，实际用 compute_* 方法

        if his_entries is not None:
            drifts.extend(self.compute_his_drift(his_entries, catalog_entries))
        if lis_entries is not None:
            drifts.extend(self.compute_lis_drift(lis_entries, catalog_entries))

        return drifts

    # ── 级别分类 ──────────────────────────────────────────────────────────

    def classify_drift_level(self, drift: DriftRecord) -> Literal["critical", "warning", "info"]:
        """根据漂移类型与字段确定级别"""
        if drift.drift_type == "removed":
            return "critical"
        if drift.drift_type == "added":
            return "warning"
        return "info"

    def should_alert(self, drift: DriftRecord, threshold: Optional[float] = None) -> bool:
        """判断是否应触发告警"""
        t = threshold if threshold is not None else self.threshold
        level_weight = {"critical": 1.0, "warning": 0.5, "info": 0.1}
        return level_weight.get(drift.level, 0) >= t

    # ── 告警回调 ──────────────────────────────────────────────────────────

    def register_alert_callback(self, callback: Callable[[DriftRecord], None]) -> None:
        """注册告警回调"""
        self._alert_callbacks.append(callback)

    def _trigger_alerts(self, drift: DriftRecord) -> None:
        for cb in self._alert_callbacks:
            try:
                cb(drift)
            except Exception as exc:
                logger.warning("Alert callback failed: %s", exc)

    # ── 辅助 ──────────────────────────────────────────────────────────────

    def _make_drift(
        self,
        drift_type: Literal["added", "removed", "modified"],
        code: str,
        old_val: Optional[Any],
        new_val: Optional[Any],
    ) -> DriftRecord:
        level = self.classify_drift_level(
            DriftRecord(
                drift_type=drift_type,
                code=code,
                his_value=old_val,
                catalog_value=new_val,
                level="info",
                detected_at=datetime.now(),
            )
        )
        return DriftRecord(
            drift_type=drift_type,
            code=code,
            his_value=old_val,
            catalog_value=new_val,
            level=level,
            detected_at=datetime.now(),
        )


# ─── DriftMonitor ────────────────────────────────────────────────────────────

class DriftMonitor:
    """实时流式监控触发器"""

    def __init__(self, detector: DriftDetector):
        self.detector = detector
        self._callbacks: List[Callable[[DriftRecord], None]] = []
        self._watcher_active = False
        self._watcher_file: Optional[Path] = None
        self._stop_event: Optional[threading.Event] = None
        self._watcher_thread: Optional[threading.Thread] = None
        self._last_entries: Optional[List[CatalogEntry]] = None

    def check_realtime_drift(
        self, new_catalog_entries: List[CatalogEntry]
    ) -> List[DriftRecord]:
        """实时流式监控检测"""
        if self._last_entries is None:
            self._last_entries = new_catalog_entries
            return []

        drifts = self.detector.compute_catalog_drift(self._last_entries, new_catalog_entries)
        self._last_entries = new_catalog_entries

        for drift in drifts:
            if self.detector.should_alert(drift):
                self._trigger_callbacks(drift)

        return drifts

    def register_alert_callback(self, callback: Callable[[DriftRecord], None]) -> None:
        """注册实时告警回调"""
        self._callbacks.append(callback)

    def start_file_watcher(
        self, directory: Path, interval_seconds: int = 30
    ) -> None:
        """启动文件监听"""
        if watchfiles is None:
            logger.warning("watchfiles not installed, file watcher unavailable")
            return

        self._stop_event = threading.Event()
        self._watcher_active = True
        self._watcher_thread = threading.Thread(
            target=self._watch_loop,
            args=(directory, interval_seconds),
            daemon=True,
        )
        self._watcher_thread.start()
        logger.info("File watcher started on %s every %ds", directory, interval_seconds)

    def _watch_loop(self, directory: Path, interval_seconds: int) -> None:
        """后台文件监听循环"""
        import json

        try:
            for changes in watchfiles.watch(str(directory), stop_event=self._stop_event):
                for change in changes:
                    event_type, path_str = change[0], change[1]
                    if path_str.endswith(".json"):
                        path = Path(path_str)
                        try:
                            with open(path, encoding="utf-8") as f:
                                data = json.load(f)
                            items = data if isinstance(data, list) else data.get("items", [])
                            new_entries = [
                                CatalogEntry(
                                    code=item.get("code") or item.get("医保编码"),
                                    name=item.get("name") or item.get("名称"),
                                    version=item.get("version") or item.get("版本号", "1.0"),
                                    effective_date=item.get("effective_date") or item.get("生效日期", "2000-01-01"),
                                    status=item.get("status") or item.get("状态", "active"),
                                )
                                for item in items
                            ]
                            self.on_file_change(event_type, path, new_entries)
                        except Exception as exc:
                            logger.error("Error processing watched file %s: %s", path, exc)
        except Exception as exc:
            logger.error("Watcher loop error: %s", exc)
        finally:
            self._watcher_active = False

    def parse_watched_file(self, path: Path) -> List[CatalogEntry]:
        """解析监听文件"""
        import json

        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        entries = []
        for item in data if isinstance(data, list) else data.get("items", []):
            entries.append(
                CatalogEntry(
                    code=item.get("code") or item.get("医保编码"),
                    name=item.get("name") or item.get("名称"),
                    version=item.get("version") or item.get("版本号", "1.0"),
                    effective_date=item.get("effective_date") or item.get("生效日期", "2000-01-01"),
                    status=item.get("status") or item.get("状态", "active"),
                )
            )
        return entries

    def on_file_change(
        self, event_type: str, path: Path, new_entries: List[CatalogEntry]
    ) -> None:
        """文件变更回调"""
        logger.info("File change event: %s on %s", event_type, path)
        # check_realtime_drift already triggers callbacks internally
        self.check_realtime_drift(new_entries)

    def stop_watcher(self) -> None:
        """停止文件监听"""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._watcher_thread is not None:
            self._watcher_thread.join(timeout=5)
        self._watcher_active = False
        self._watcher_file = None
        logger.info("File watcher stopped")

    def _trigger_callbacks(self, drift: DriftRecord) -> None:
        for cb in self._callbacks:
            try:
                cb(drift)
            except Exception as exc:
                logger.warning("Realtime callback failed: %s", exc)


# ─── AlertDeduplicator ──────────────────────────────────────────────────────

class AlertDeduplicator:
    """告警去重器（同编码同类型在 cooldown 窗口内只产生一次告警）"""

    def __init__(self):
        self._seen: dict[tuple[str, str], datetime] = {}

    def should_suppress(
        self,
        code: str,
        drift_type: str,
        cooldown_seconds: int = 300,
    ) -> bool:
        key = (code, drift_type)
        last = self._seen.get(key)
        if last is None:
            return False
        elapsed = (datetime.now() - last).total_seconds()
        if elapsed < cooldown_seconds:
            return True
        self._seen[key] = datetime.now()
        return False

    def record(self, code: str, drift_type: str) -> None:
        self._seen[(code, drift_type)] = datetime.now()