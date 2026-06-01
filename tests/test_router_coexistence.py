"""Tests for M4 router coexistence and priority logic"""

import pytest
from datetime import date, timedelta

from drift_gateway.core.router import (
    SettlementRouter,
    RoutingDecision,
    AuditTrail,
)


class MockEntry:
    def __init__(self, code, eff_date, status="active", catalog_code=None):
        self.code = code
        self.effective_date = eff_date
        self.status = status
        self.catalog_code = catalog_code or code


class TestCheckOverlapWindow:
    """Test check_overlap_window for coexistence period detection"""

    def setup_method(self):
        self.router = SettlementRouter(buffer_days=30)

    def test_within_buffer_returns_true(self):
        """Days within buffer window returns True"""
        old_eff = date(2025, 1, 1)
        new_eff = date(2025, 1, 20)  # 19 days apart, within 30-day buffer
        assert self.router.check_overlap_window(old_eff, new_eff, buffer_days=30) is True

    def test_exactly_at_buffer_boundary(self):
        """Exactly at buffer boundary returns True"""
        old_eff = date(2025, 1, 1)
        new_eff = date(2025, 1, 31)  # exactly 30 days
        assert self.router.check_overlap_window(old_eff, new_eff, buffer_days=30) is True

    def test_outside_buffer_returns_false(self):
        """Days beyond buffer returns False"""
        old_eff = date(2025, 1, 1)
        new_eff = date(2025, 3, 1)  # 59 days apart
        assert self.router.check_overlap_window(old_eff, new_eff, buffer_days=30) is False

    def test_new_effective_before_old_returns_false(self):
        """When new effective is before old, returns False"""
        old_eff = date(2025, 6, 1)
        new_eff = date(2025, 1, 1)
        assert self.router.check_overlap_window(old_eff, new_eff, buffer_days=30) is False

    def test_custom_buffer_days(self):
        """Custom buffer days parameter is respected"""
        old_eff = date(2025, 1, 1)
        new_eff = date(2025, 1, 5)  # 4 days, within 7-day buffer
        assert self.router.check_overlap_window(old_eff, new_eff, buffer_days=7) is True
        # Outside buffer
        assert self.router.check_overlap_window(old_eff, new_eff, buffer_days=3) is False


class TestGetActiveCodesOnDate:
    """Test get_active_codes_on_date for finding valid codes on a settlement date"""

    def setup_method(self):
        self.router = SettlementRouter(buffer_days=30)

    def test_single_active_code(self):
        """Single code effective before target date is included"""
        entries = [MockEntry("A", date(2025, 1, 1))]
        active = self.router.get_active_codes_on_date(entries, date(2025, 6, 1))
        assert "A" in active

    def test_multiple_active_codes(self):
        """Multiple codes effective before target date are included"""
        entries = [
            MockEntry("A", date(2025, 1, 1)),
            MockEntry("B", date(2025, 3, 1)),
            MockEntry("C", date(2025, 12, 1)),
        ]
        active = self.router.get_active_codes_on_date(entries, date(2025, 6, 1))
        assert "A" in active
        assert "B" in active
        assert "C" not in active

    def test_excludes_future_codes(self):
        """Codes effective after target date are excluded"""
        entries = [
            MockEntry("A", date(2025, 1, 1)),
            MockEntry("B", date(2025, 10, 1)),
        ]
        active = self.router.get_active_codes_on_date(entries, date(2025, 6, 1))
        assert "A" in active
        assert "B" not in active

    def test_excludes_archived(self):
        """Archived codes are excluded"""
        entries = [
            MockEntry("A", date(2025, 1, 1), status="active"),
            MockEntry("B", date(2025, 1, 1), status="archived"),
        ]
        active = self.router.get_active_codes_on_date(entries, date(2025, 6, 1))
        assert "A" in active
        assert "B" not in active

    def test_code_without_effective_date_is_permanent(self):
        """Entries without effective_date are treated as permanently active"""
        entries = [MockEntry("A", None)]
        active = self.router.get_active_codes_on_date(entries, date(2099, 12, 31))
        assert "A" in active

    def test_empty_entries_returns_empty_set(self):
        """Empty entries list returns empty set"""
        active = self.router.get_active_codes_on_date([], date(2025, 6, 1))
        assert active == set()


class TestDecidePriority:
    """Test decide_priority for old/new/both priority resolution"""

    def setup_method(self):
        self.router = SettlementRouter(buffer_days=30)

    def test_old_entry_none_returns_new(self):
        """When old_entry is None, returns new"""
        result = self.router.decide_priority(None, {"code": "A"}, date.today())
        assert result == "new"

    def test_new_entry_none_returns_old(self):
        """When new_entry is None, returns old"""
        result = self.router.decide_priority({"code": "A"}, None, date.today())
        assert result == "old"

    def test_no_coexistence_before_new_effective(self):
        """Before new version effective, returns old"""
        old_entry = MockEntry("A", date(2025, 1, 1))
        new_entry = MockEntry("A", date(2025, 10, 1))
        result = self.router.decide_priority(old_entry, new_entry, date(2025, 6, 1))
        assert result == "old"

    def test_no_coexistence_after_new_effective(self):
        """After new version effective, returns new"""
        old_entry = MockEntry("A", date(2025, 1, 1))
        new_entry = MockEntry("A", date(2025, 6, 1))
        result = self.router.decide_priority(old_entry, new_entry, date(2025, 10, 1))
        assert result == "new"

    def test_coexistence_returns_both(self):
        """Within coexistence window, returns both"""
        old_entry = MockEntry("A", date(2025, 1, 1))
        new_entry = MockEntry("A", date(2025, 6, 1))  # 151 days apart, no coexistence with buffer 30
        # Use dates within 30-day buffer
        old_entry = MockEntry("A", date(2025, 1, 1))
        new_entry = MockEntry("A", date(2025, 1, 20))  # 19 days apart, within buffer 30
        # Settlement date during coexistence period
        result = self.router.decide_priority(old_entry, new_entry, date(2025, 2, 1))
        assert result == "both"


class TestGenerateRoutingAuditTrail:
    """Test generate_routing_audit_trail for audit trail generation"""

    def setup_method(self):
        self.router = SettlementRouter(buffer_days=30)

    def test_audit_trail_contains_decision(self):
        """Generated audit trail contains the routing decision"""
        decision = RoutingDecision(
            code="A001",
            route="new",
            confidence=0.9,
            reason="新版编码更准确",
        )
        trail = self.router.generate_routing_audit_trail(decision, {"user": "test_user", "action": "intake"})
        assert trail.code == "A001"
        assert trail.decision.route == "new"
        assert trail.decision.confidence == 0.9

    def test_audit_trail_contains_context(self):
        """Generated audit trail contains the provided context"""
        decision = RoutingDecision(
            code="A001",
            route="new",
            confidence=0.9,
            reason="测试",
        )
        context = {"user": "test_user", "department": "medical", "batch_id": "B001"}
        trail = self.router.generate_routing_audit_trail(decision, context)
        assert trail.context["user"] == "test_user"
        assert trail.context["department"] == "medical"
        assert trail.context["batch_id"] == "B001"

    def test_audit_trail_has_timestamp(self):
        """Generated audit trail has a timestamp"""
        decision = RoutingDecision(
            code="A001",
            route="old",
            confidence=0.7,
            reason="旧版仍在使用",
        )
        trail = self.router.generate_routing_audit_trail(decision, {})
        assert trail.timestamp is not None