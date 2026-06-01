"""
Tests for Pydantic schemas.
"""
from datetime import date, datetime
from drift_gateway.models.schemas import (
    CatalogEntry,
    HisDrugEntry,
    LisMappingEntry,
    DriftRecord,
    LineageNode,
    AlignmentReport,
    AlertRecord,
    AuditEntry,
)


def test_catalog_entry():
    entry = CatalogEntry(
        code="J01CR02",
        name="阿莫西林",
        version="V1.0",
        effective_date=date(2025, 1, 1),
        status="active",
    )
    assert entry.code == "J01CR02"
    assert entry.status == "active"


def test_his_drug_entry():
    entry = HisDrugEntry(
        code="H001",
        name="阿莫西林胶囊",
        catalog_code="J01CR02",
        version="V1.0",
        department="药剂科",
    )
    assert entry.department == "药剂科"


def test_lis_mapping_entry():
    entry = LisMappingEntry(
        lis_code="L001",
        lis_name="肝功能全套",
        catalog_code="C01",
        mapping_version="V2.1",
    )
    assert entry.catalog_code == "C01"


def test_drift_record():
    record = DriftRecord(
        drift_type="modified",
        code="J01CR02",
        his_value="10mg",
        catalog_value="8mg",
        level="warning",
    )
    assert record.level == "warning"
    assert record.drift_type == "modified"


def test_lineage_node():
    node = LineageNode(
        node_id="n1",
        code="J01CR02",
        version="V1.0",
        source="catalog",
        parent_node_id=None,
    )
    assert node.source == "catalog"


def test_alignment_report():
    report = AlignmentReport(
        report_id="R001",
        total_codes=100,
        drift_count=5,
    )
    assert report.drift_count == 5
    assert len(report.drift_records) == 0


def test_alert_record():
    record = DriftRecord(
        drift_type="added",
        code="J01CR02",
        level="critical",
    )
    alert = AlertRecord(
        alert_id="A001",
        drift_record=record,
    )
    assert alert.acknowledged is False


def test_audit_entry():
    entry = AuditEntry(
        entry_id="E001",
        operation="intake",
        code="J01CR02",
        version="V1.0",
        operator="system",
    )
    assert entry.ip_address is None