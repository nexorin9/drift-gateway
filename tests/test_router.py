"""Tests for M4 Settlement Router"""

import pytest
from datetime import date, datetime, timedelta

from drift_gateway.core.router import (
    SettlementRouter,
    RoutingDecision,
    RoutingConflict,
    BatchValidationResult,
    AuditTrail,
    Settlement,
)


class TestSettlementRouter:
    """Test SettlementRouter core functionality"""

    def setup_method(self):
        self.router = SettlementRouter(buffer_days=30)

    # ── is_coexistence_period ──────────────────────────────────────────────

    def test_is_coexistence_period_returns_true_when_in_window(self):
        """新版生效后，旧版在 buffer 期内仍可使用"""
        class MockEntry:
            def __init__(self, code, eff_date):
                self.code = code
                self.effective_date = eff_date

        old_entry = MockEntry("A", date(2025, 1, 1))
        new_entry = MockEntry("A", date(2025, 1, 31))  # 30 days apart, within 30-day buffer

        result = self.router.is_coexistence_period(old_entry, new_entry)
        assert result is True

    def test_is_coexistence_period_returns_false_when_no_overlap(self):
        """新版生效日期早于旧版时无共存期"""
        class MockEntry:
            def __init__(self, code, eff_date):
                self.code = code
                self.effective_date = eff_date

        old_entry = MockEntry("A", date(2025, 6, 1))
        new_entry = MockEntry("A", date(2025, 1, 1))

        result = self.router.is_coexistence_period(old_entry, new_entry)
        assert result is False

    def test_is_coexistence_period_handles_none_entries(self):
        """None 条目返回 False"""
        result = self.router.is_coexistence_period(None, None)
        assert result is False

    # ── check_overlap_window ────────────────────────────────────────────────

    def test_check_overlap_window_within_buffer(self):
        """gap == buffer 时视为跨越边界（在 buffer 临界点）"""
        old_eff = date(2025, 1, 1)
        new_eff = date(2025, 1, 31)  # exactly 30 days apart, >= 30 → True

        result = self.router.check_overlap_window(old_eff, new_eff, buffer_days=30)
        assert result is True

    def test_check_overlap_window_outside_buffer(self):
        """gap < buffer 时尚未到达边界"""
        old_eff = date(2025, 1, 1)
        new_eff = date(2025, 2, 1)  # 31 days apart, > 30-day buffer

        result = self.router.check_overlap_window(old_eff, new_eff, buffer_days=30)
        assert result is False

    # ── resolve_route ──────────────────────────────────────────────────────

    def test_resolve_route_with_no_entries(self):
        """无可用条目时返回 unknown"""
        decision = self.router.resolve_route("X", [], date.today())
        assert decision.route == "unknown"
        assert decision.confidence == 0.0

    def test_resolve_route_with_single_entry(self):
        """单一有效编码返回确定路由"""
        class MockEntry:
            def __init__(self, code, eff_date, status="active"):
                self.code = code
                self.effective_date = eff_date
                self.status = status

        entries = [MockEntry("A", date(2025, 1, 1))]
        decision = self.router.resolve_route("A", entries, date(2025, 6, 1))
        assert decision.route in ("old", "new")
        assert decision.confidence == 1.0

    # ── get_active_codes_on_date ────────────────────────────────────────────

    def test_get_active_codes_on_date(self):
        """返回指定日期内有效的编码"""
        class MockEntry:
            def __init__(self, code, eff_date, status="active"):
                self.code = code
                self.effective_date = eff_date
                self.status = status

        entries = [
            MockEntry("A", date(2025, 1, 1)),
            MockEntry("B", date(2025, 6, 1)),
            MockEntry("C", date(2025, 12, 1)),
        ]

        active = self.router.get_active_codes_on_date(entries, date(2025, 6, 15))
        assert "A" in active
        assert "B" in active
        assert "C" not in active

    def test_get_active_codes_excludes_archived(self):
        """archived 条目不计入有效编码"""
        class MockEntry:
            def __init__(self, code, eff_date, status="active"):
                self.code = code
                self.effective_date = eff_date
                self.status = status

        entries = [MockEntry("A", date(2025, 1, 1), status="archived")]
        active = self.router.get_active_codes_on_date(entries, date(2025, 6, 1))
        assert "A" not in active

    # ── decide_priority ────────────────────────────────────────────────────

    def test_decide_priority_old_entry_none(self):
        """旧条目为 None 返回 new"""
        result = self.router.decide_priority(None, {"code": "A"}, date.today())
        assert result == "new"

    def test_decide_priority_new_entry_none(self):
        """新条目为 None 返回 old"""
        result = self.router.decide_priority({"code": "A"}, None, date.today())
        assert result == "old"

    def test_decide_priority_coexistence_returns_both(self):
        """共存期内返回 both"""
        class MockEntry:
            def __init__(self, eff_date):
                self.effective_date = eff_date

        old_entry = MockEntry(date(2025, 1, 1))
        new_entry = MockEntry(date(2025, 1, 31))  # 30 days apart, within 30-day buffer

        result = self.router.decide_priority(old_entry, new_entry, date(2025, 7, 1))
        assert result == "both"

    # ── decide_settlement_route ────────────────────────────────────────────

    def test_decide_settlement_route(self):
        """批量结算路由"""
        from drift_gateway.models.schemas import DriftRecord

        drifts = [
            DriftRecord(
                drift_type="modified",
                code="A001",
                his_value="v1",
                catalog_value="v2",
                level="warning",
                detected_at=datetime.now(),
            )
        ]

        decisions = self.router.decide_settlement_route(date(2025, 6, 1), drifts)
        assert isinstance(decisions, dict)

    # ── validate_settlement_batch ──────────────────────────────────────────

    def test_validate_settlement_batch(self):
        """批量校验结算记录"""
        settlements = [
            Settlement(
                settlement_id="S1",
                code="A001",
                amount=100.0,
                settlement_date=date(2025, 6, 1),
            ),
            Settlement(
                settlement_id="S2",
                code="A002",
                amount=200.0,
                settlement_date=date(2025, 6, 1),
            ),
        ]

        result = self.router.validate_settlement_batch(settlements)
        assert result.total == 2
        assert result.passed + result.failed == 2

    # ── detect_routing_conflict ────────────────────────────────────────────

    def test_detect_routing_conflict_with_single_decision(self):
        """单一决策无冲突"""
        decisions = [
            RoutingDecision(code="A", route="new", confidence=0.9, reason="test")
        ]
        conflict = self.router.detect_routing_conflict("A", decisions)
        assert conflict is None

    def test_detect_routing_conflict_with_divergent_routes(self):
        """多决策路由不同时检测到冲突"""
        decisions = [
            RoutingDecision(code="A", route="old", confidence=0.7, reason="test1"),
            RoutingDecision(code="A", route="new", confidence=0.9, reason="test2"),
        ]
        conflict = self.router.detect_routing_conflict("A", decisions)
        assert conflict is not None
        assert conflict.code == "A"
        assert conflict.resolved_decision.route == "new"

    # ── resolve_conflict ────────────────────────────────────────────────────

    def test_resolve_conflict_picks_highest_confidence(self):
        """冲突裁决取置信度最高"""
        conflict = RoutingConflict(
            code="A",
            decisions=[
                RoutingDecision(code="A", route="old", confidence=0.7, reason="lower"),
                RoutingDecision(code="A", route="new", confidence=0.9, reason="higher"),
            ],
        )
        resolved = self.router.resolve_conflict(conflict)
        assert resolved.confidence == 0.9
        assert resolved.route == "new"

    def test_resolve_conflict_raises_on_empty(self):
        """空决策列表抛出异常"""
        conflict = RoutingConflict(code="A", decisions=[], resolved_decision=None)
        with pytest.raises(ValueError):
            self.router.resolve_conflict(conflict)

    # ── get_routing_explanation ─────────────────────────────────────────────

    def test_get_routing_explanation(self):
        """生成可读裁决说明"""
        decision = RoutingDecision(
            code="A001",
            route="new",
            confidence=0.9,
            reason="新版编码更准确",
        )
        explanation = self.router.get_routing_explanation("A001", decision)
        assert "A001" in explanation
        assert "新版" in explanation

    # ── generate_routing_audit_trail ──────────────────────────────────────

    def test_generate_routing_audit_trail(self):
        """生成审计链路"""
        decision = RoutingDecision(
            code="A001",
            route="new",
            confidence=0.9,
            reason="测试",
        )
        trail = self.router.generate_routing_audit_trail(decision, {"user": "test"})
        assert trail.code == "A001"
        assert trail.decision.route == "new"
        assert trail.timestamp is not None