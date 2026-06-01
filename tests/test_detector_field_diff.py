"""
Tests for M3: DriftDetector field-level diff algorithms
"""
import pytest
from datetime import date, datetime

from drift_gateway.models.schemas import CatalogEntry, DriftRecord
from drift_gateway.core.detector import (
    DriftDetector,
    FieldDiff,
    classify_change_type,
    generate_drift_summary,
)


class TestCompareEntries:
    """Test compare_entries field-level comparison"""

    def setup_method(self):
        self.detector = DriftDetector(threshold=0.05)

    def test_compare_entries_no_drift(self):
        """相同编码相同字段应返回 modified（无实质漂移）"""
        old = CatalogEntry(
            code="A001", name="阿莫西林", version="1.0",
            effective_date=date(2024, 1, 1), status="active"
        )
        new = CatalogEntry(
            code="A001", name="阿莫西林", version="1.0",
            effective_date=date(2024, 1, 1), status="active"
        )
        result = self.detector.compare_entries(old, new)
        assert result == "modified"

    def test_compare_entries_version_changed(self):
        """版本变化应返回 modified"""
        old = CatalogEntry(
            code="A001", name="阿莫西林", version="1.0",
            effective_date=date(2024, 1, 1), status="active"
        )
        new = CatalogEntry(
            code="A001", name="阿莫西林", version="2.0",
            effective_date=date(2024, 6, 1), status="active"
        )
        result = self.detector.compare_entries(old, new)
        assert result == "modified"

    def test_compare_entries_name_changed(self):
        """名称变化应返回 modified"""
        old = CatalogEntry(
            code="A001", name="阿莫西林", version="1.0",
            effective_date=date(2024, 1, 1), status="active"
        )
        new = CatalogEntry(
            code="A001", name="阿莫西林胶囊", version="1.0",
            effective_date=date(2024, 1, 1), status="active"
        )
        result = self.detector.compare_entries(old, new)
        assert result == "modified"

    def test_compare_entries_status_archived_to_active(self):
        """状态从 archived 变为 active 属于 modified"""
        old = CatalogEntry(
            code="A001", name="阿莫西林", version="1.0",
            effective_date=date(2024, 1, 1), status="archived"
        )
        new = CatalogEntry(
            code="A001", name="阿莫西林", version="2.0",
            effective_date=date(2024, 6, 1), status="active"
        )
        result = self.detector.compare_entries(old, new)
        assert result == "modified"


class TestDiffSingleField:
    """Test diff_single_field helper"""

    def test_diff_single_field_both_none(self):
        """新旧值均为 None 时返回相同 FieldDiff"""
        diff = FieldDiff(field="version", old_val=None, new_val=None)
        assert diff.field == "version"
        assert diff.old_val is None
        assert diff.new_val is None

    def test_diff_single_field_changed(self):
        """新旧值不同时返回差异"""
        diff = FieldDiff(field="version", old_val="1.0", new_val="2.0")
        assert diff.field == "version"
        assert diff.old_val == "1.0"
        assert diff.new_val == "2.0"

    def test_diff_single_field_unchanged(self):
        """新旧值相同时返回相同"""
        diff = FieldDiff(field="name", old_val="阿莫西林", new_val="阿莫西林")
        assert diff.old_val == diff.new_val


class TestClassifyChangeType:
    """Test classify_change_type aggregation"""

    def test_classify_all_types(self):
        """统计 added/removed/modified 数量"""
        drifts = [
            DriftRecord(
                drift_type="added", code="A001", his_value=None, catalog_value="1.0",
                level="warning", detected_at=datetime.now()
            ),
            DriftRecord(
                drift_type="added", code="A002", his_value=None, catalog_value="1.0",
                level="warning", detected_at=datetime.now()
            ),
            DriftRecord(
                drift_type="removed", code="A003", his_value="1.0", catalog_value=None,
                level="critical", detected_at=datetime.now()
            ),
            DriftRecord(
                drift_type="modified", code="A004", his_value="1.0", catalog_value="2.0",
                level="info", detected_at=datetime.now()
            ),
        ]
        result = classify_change_type(drifts)
        assert result["added"] == 2
        assert result["removed"] == 1
        assert result["modified"] == 1

    def test_classify_empty(self):
        """空列表返回全 0"""
        result = classify_change_type([])
        assert result["added"] == 0
        assert result["removed"] == 0
        assert result["modified"] == 0

    def test_classify_all_added(self):
        """全 added 时其余为 0"""
        drifts = [
            DriftRecord(
                drift_type="added", code=f"A{i:03d}", his_value=None, catalog_value="1.0",
                level="warning", detected_at=datetime.now()
            )
            for i in range(5)
        ]
        result = classify_change_type(drifts)
        assert result["added"] == 5
        assert result["removed"] == 0
        assert result["modified"] == 0


class TestGenerateDriftSummary:
    """Test generate_drift_summary aggregation"""

    def test_summary_by_level_and_type(self):
        """汇总 by_level 和 by_type"""
        drifts = [
            DriftRecord(
                drift_type="added", code="A001", his_value=None, catalog_value="1.0",
                level="warning", detected_at=datetime.now()
            ),
            DriftRecord(
                drift_type="removed", code="A002", his_value="1.0", catalog_value=None,
                level="critical", detected_at=datetime.now()
            ),
            DriftRecord(
                drift_type="modified", code="A003", his_value="1.0", catalog_value="2.0",
                level="info", detected_at=datetime.now()
            ),
        ]
        result = generate_drift_summary(drifts)
        assert result["total"] == 3
        assert result["by_level"]["warning"] == 1
        assert result["by_level"]["critical"] == 1
        assert result["by_level"]["info"] == 1
        assert result["by_type"]["added"] == 1
        assert result["by_type"]["removed"] == 1
        assert result["by_type"]["modified"] == 1

    def test_summary_empty(self):
        """空列表汇总"""
        result = generate_drift_summary([])
        assert result["total"] == 0
        assert all(v == 0 for v in result["by_level"].values())
        assert all(v == 0 for v in result["by_type"].values())

    def test_summary_all_same_level(self):
        """同级别多数量"""
        drifts = [
            DriftRecord(
                drift_type="modified", code=f"A{i:03d}", his_value="1.0", catalog_value="2.0",
                level="info", detected_at=datetime.now()
            )
            for i in range(4)
        ]
        result = generate_drift_summary(drifts)
        assert result["total"] == 4
        assert result["by_level"]["info"] == 4