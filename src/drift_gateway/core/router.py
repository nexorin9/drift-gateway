"""M4: 结算一致性校验引擎 — 多版本共存期路由策略裁决，新旧编码共存时正确路由"""

from datetime import date, datetime, timedelta
from typing import Dict, List, Literal, Optional, Any
from pydantic import BaseModel, Field

logger = __import__("logging").getLogger(__name__)


# ─── RoutingDecision ────────────────────────────────────────────────────────

class RoutingDecision(BaseModel):
    """路由决策结果"""
    code: str = Field(..., description="编码")
    old_code: Optional[str] = Field(None, description="旧编码")
    new_code: Optional[str] = Field(None, description="新编码")
    route: Literal["old", "new", "both", "unknown"] = Field(..., description="路由结果")
    confidence: float = Field(..., ge=0.0, le=1.0, description="置信度")
    reason: str = Field(..., description="裁决说明")


# ─── RoutingConflict ─────────────────────────────────────────────────────────

class RoutingConflict(BaseModel):
    """路由冲突报告"""
    code: str = Field(..., description="冲突编码")
    decisions: List[RoutingDecision] = Field(..., description="冲突的决策列表")
    resolved_decision: Optional[RoutingDecision] = Field(None, description="裁决后的决策")


# ─── BatchValidationResult ───────────────────────────────────────────────────

class BatchValidationResult(BaseModel):
    """批量结算校验结果"""
    total: int = Field(..., description="总笔数")
    passed: int = Field(..., description="通过笔数")
    failed: int = Field(..., description="失败笔数")
    routing_decisions: List[RoutingDecision] = Field(default_factory=list)
    conflicts: List[RoutingConflict] = Field(default_factory=list)


# ─── AuditTrail ──────────────────────────────────────────────────────────────

class AuditTrail(BaseModel):
    """路由审计链路"""
    code: str
    decision: RoutingDecision
    context: Dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.now)


# ─── Settlement ─────────────────────────────────────────────────────────────

class Settlement(BaseModel):
    """结算记录"""
    settlement_id: str
    code: str
    amount: float
    settlement_date: date
    his_version: Optional[str] = None
    catalog_version: Optional[str] = None


# ─── SettlementRouter ────────────────────────────────────────────────────────

class SettlementRouter:
    """结算一致性校验引擎：多版本共存期路由策略裁决"""

    def __init__(self, buffer_days: Optional[int] = None):
        from ..config import CONFIG
        self.buffer_days = buffer_days if buffer_days is not None else CONFIG.COEXISTENCE_BUFFER_DAYS

    # ── 共存期检测 ──────────────────────────────────────────────────────────

    def is_coexistence_period(
        self,
        old_entry: Any,
        new_entry: Any,
    ) -> bool:
        """检测新旧编码是否同时生效（存在共存窗口）"""
        if old_entry is None or new_entry is None:
            return False

        old_effective = getattr(old_entry, "effective_date", None)
        new_effective = getattr(new_entry, "effective_date", None)

        if old_effective is None or new_effective is None:
            return False

        # 新版生效后，旧版在 buffer 期内仍可使用
        if isinstance(old_effective, str):
            old_effective = date.fromisoformat(old_effective)
        if isinstance(new_effective, str):
            new_effective = date.fromisoformat(new_effective)

        # 新版生效日期晚于旧版
        if new_effective <= old_effective:
            return False

        # 检查是否在共存窗口内（buffer_days）
        return self.check_overlap_window(old_effective, new_effective)

    def check_overlap_window(
        self,
        old_effective: date,
        new_effective: date,
        buffer_days: Optional[int] = None,
    ) -> bool:
        """检测两个生效日期是否存在重叠窗口（new在old的buffer期内）"""
        buf = buffer_days if buffer_days is not None else self.buffer_days

        if new_effective <= old_effective:
            return False

        # 共存窗口：new在old的buffer_days内
        return (new_effective - old_effective).days <= buf

    # ── 路由决策 ────────────────────────────────────────────────────────────

    def resolve_route(
        self,
        code: str,
        entries: List[Any],
        settlement_date: date,
    ) -> RoutingDecision:
        """给定编码和候选条目集合，裁决最优路由"""
        if not entries:
            return RoutingDecision(
                code=code,
                route="unknown",
                confidence=0.0,
                reason="无可用条目",
            )

        active_codes = self.get_active_codes_on_date(entries, settlement_date)

        if not active_codes:
            return RoutingDecision(
                code=code,
                route="unknown",
                confidence=0.0,
                reason=f"结算日期 {settlement_date} 无有效编码",
            )

        if len(active_codes) == 1:
            chosen = next(iter(active_codes))
            return RoutingDecision(
                code=code,
                old_code=chosen if chosen != code else None,
                new_code=chosen if chosen == code else None,
                route="new" if chosen == code else "old",
                confidence=1.0,
                reason=f"唯一有效编码 {chosen}",
            )

        # 多于一个有效编码 → 共存期
        return self._decide_coexistence(code, active_codes, settlement_date)

    def _decide_coexistence(
        self,
        code: str,
        active_codes: set[str],
        settlement_date: date,
    ) -> RoutingDecision:
        """共存期内裁决：新编码优先（更新版更准确）"""
        return RoutingDecision(
            code=code,
            old_code=code,
            new_code=code,
            route="both",
            confidence=0.8,
            reason=f"共存期检测到 {len(active_codes)} 个有效编码，路由至双方",
        )

    def get_active_codes_on_date(
        self,
        entries: List[Any],
        target_date: date,
    ) -> set[str]:
        """返回指定日期内有效的编码集合"""
        active: set[str] = set()
        for entry in entries:
            effective = getattr(entry, "effective_date", None)
            status = getattr(entry, "status", "active")

            if status == "archived":
                continue

            if effective is None:
                # 无生效日期假设为永久有效
                active.add(getattr(entry, "code", None) or getattr(entry, "catalog_code", None))
                continue

            if isinstance(effective, str):
                effective = date.fromisoformat(effective)

            # 简单的有效性判断：effective_date <= target_date
            if effective <= target_date:
                active.add(getattr(entry, "code", None) or getattr(entry, "catalog_code", None))

        return active

    def decide_priority(
        self,
        old_entry: Any,
        new_entry: Any,
        settlement_date: date,
    ) -> Literal["old", "new", "both"]:
        """在新旧条目之间裁决优先级"""
        if old_entry is None:
            return "new"
        if new_entry is None:
            return "old"

        if not self.is_coexistence_period(old_entry, new_entry):
            # 无共存期：按结算日期选择
            old_eff = getattr(old_entry, "effective_date", None)
            new_eff = getattr(new_entry, "effective_date", None)

            if isinstance(old_eff, str):
                old_eff = date.fromisoformat(old_eff)
            if isinstance(new_eff, str):
                new_eff = date.fromisoformat(new_eff)

            if old_eff and new_eff:
                if old_eff <= settlement_date < new_eff:
                    return "old"
                if new_eff <= settlement_date:
                    return "new"

            return "new"

        return "both"

    def decide_settlement_route(
        self,
        settlement_date: date,
        drift_records: List[Any],
    ) -> Dict[str, str]:
        """批量结算路由：对一组漂移记录生成路由映射"""
        decisions: Dict[str, str] = {}

        for drift in drift_records:
            code = getattr(drift, "code", None)
            if code is None:
                continue

            route = self.resolve_route(code, [], settlement_date)
            decisions[code] = route.route

        return decisions

    def validate_settlement_batch(
        self,
        settlements: List[Settlement],
    ) -> BatchValidationResult:
        """批量校验结算记录"""
        passed = 0
        failed = 0
        routing_decisions: List[RoutingDecision] = []
        conflicts: List[RoutingConflict] = []

        decisions_by_code: Dict[str, List[RoutingDecision]] = {}

        for settlement in settlements:
            decision = self.resolve_route(
                settlement.code,
                [],
                settlement.settlement_date,
            )
            routing_decisions.append(decision)

            key = settlement.code
            if key not in decisions_by_code:
                decisions_by_code[key] = []
            decisions_by_code[key].append(decision)

            if decision.route != "unknown":
                passed += 1
            else:
                failed += 1

        # 检测冲突
        for code, decs in decisions_by_code.items():
            if len(decs) > 1:
                routes = {d.route for d in decs}
                if len(routes) > 1:
                    conflict = self.detect_routing_conflict(code, decs)
                    if conflict:
                        conflicts.append(conflict)

        return BatchValidationResult(
            total=len(settlements),
            passed=passed,
            failed=failed,
            routing_decisions=routing_decisions,
            conflicts=conflicts,
        )

    # ── 冲突检测 ──────────────────────────────────────────────────────────

    def detect_routing_conflict(
        self,
        code: str,
        decisions: List[RoutingDecision],
    ) -> Optional[RoutingConflict]:
        """检测路由冲突：当多个漂移规则同时命中同一编码时"""
        if len(decisions) < 2:
            return None

        routes = [d.route for d in decisions]
        unique_routes = set(routes)

        if len(unique_routes) > 1:
            # 存在冲突，取置信度最高的决策
            resolved = max(decisions, key=lambda d: d.confidence)
            return RoutingConflict(
                code=code,
                decisions=decisions,
                resolved_decision=resolved,
            )

        return None

    def resolve_conflict(
        self,
        conflict: RoutingConflict,
    ) -> RoutingDecision:
        """按优先级策略裁决冲突：置信度优先，其次新编码优先"""
        if not conflict.decisions:
            raise ValueError("No decisions to resolve conflict")

        # 策略1：取置信度最高
        return max(conflict.decisions, key=lambda d: d.confidence)

    # ── 可读说明 ───────────────────────────────────────────────────────────

    def get_routing_explanation(
        self,
        code: str,
        decision: RoutingDecision,
    ) -> str:
        """生成人可读的路由裁决说明"""
        route_messages = {
            "old": f"编码 {code} 建议使用旧版编码进行结算",
            "new": f"编码 {code} 建议使用新版编码进行结算",
            "both": f"编码 {code} 在共存期内，新旧编码均可结算",
            "unknown": f"编码 {code} 无法确定路由，建议人工确认",
        }
        base = route_messages.get(decision.route, "未知路由")
        return f"{base}（置信度: {decision.confidence:.0%}）。原因: {decision.reason}"

    # ── 审计链路 ──────────────────────────────────────────────────────────

    def generate_routing_audit_trail(
        self,
        decision: RoutingDecision,
        context: Dict[str, Any],
    ) -> AuditTrail:
        """生成路由审计链路"""
        return AuditTrail(
            code=decision.code,
            decision=decision,
            context=context,
            timestamp=datetime.now(),
        )