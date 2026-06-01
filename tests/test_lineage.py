"""Tests for lineage.py (M5)."""

import json
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest

from drift_gateway.models.schemas import (
    DriftRecord,
    LineageNode,
)
from drift_gateway.core.lineage import (
    LineageGenerator,
    InvestigationReport,
    LineageReport,
    LineageGraph,
)


class TestLineageGenerator:
    """Test LineageGenerator."""

    def test_build_lineage_graph_empty(self):
        """Test build_lineage_graph with no storage service."""
        gen = LineageGenerator(storage_service=None)
        result = gen.build_lineage_graph("TEST001", date(2024, 1, 1), date(2024, 12, 31))
        assert result == []

    def test_build_cross_system_lineage_empty(self):
        """Test cross-system lineage with no storage."""
        gen = LineageGenerator(storage_service=None)
        result = gen.build_cross_system_lineage("TEST001", ["catalog", "his"])
        assert result == []

    def test_link_lineage_nodes(self):
        """Test linking nodes into a graph."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 1, 1), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="catalog",
                timestamp=datetime(2024, 6, 1), parent_node_id="n1",
            ),
            LineageNode(
                node_id="n3", code="C001", version="v3", source="catalog",
                timestamp=datetime(2024, 12, 1), parent_node_id="n2",
            ),
        ]
        gen = LineageGenerator()
        graph = gen.link_lineage_nodes(nodes)
        assert isinstance(graph, LineageGraph)
        assert len(graph.nodes) == 3
        assert len(graph.edges) == 2

    def test_compute_first_occurrence(self):
        """Test first occurrence date computation."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 6, 15), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="catalog",
                timestamp=datetime(2024, 12, 1), parent_node_id="n1",
            ),
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        first_date = gen.compute_first_occurrence("C001", graph)
        assert first_date == date(2024, 6, 15)

    def test_compute_drift_contribution(self):
        """Test drift contribution calculation."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime.now(), parent_node_id=None,
            ),
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        contrib = gen.compute_drift_contribution("C001", graph)
        assert 0.0 <= contrib <= 1.0

    def test_compute_drift_contribution_empty(self):
        """Test drift contribution with no nodes."""
        gen = LineageGenerator()
        graph = LineageGraph(nodes=[], edges=[])
        contrib = gen.compute_drift_contribution("C001", graph)
        assert contrib == 0.0

    def test_generate_drift_investigation_report(self):
        """Test drift investigation report generation."""
        drift = DriftRecord(
            drift_type="modified",
            code="TEST001",
            his_value="old_value",
            catalog_value="new_value",
            level="warning",
        )
        gen = LineageGenerator(storage_service=None)
        report = gen.generate_drift_investigation_report(drift)
        assert isinstance(report, InvestigationReport)
        assert report.drift_record.code == "TEST001"
        assert "modified" in report.conclusion

    def test_generate_settlement_lineage_report(self):
        """Test settlement lineage report generation."""
        gen = LineageGenerator()
        report = gen.generate_settlement_lineage_report("SETTLE001")
        assert isinstance(report, LineageReport)
        assert report.code == "SETTLE001"
        assert report.format == "json"

    def test_export_lineage_json_empty(self):
        """Test JSON export with no storage service."""
        gen = LineageGenerator(storage_service=None)
        result = gen.export_lineage_json("TEST001")
        assert result["code"] == "TEST001"
        assert result["nodes"] == []

    def test_render_lineage_html(self):
        """Test HTML rendering with D3.js."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime.now(), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="his",
                timestamp=datetime.now(), parent_node_id="n1",
            ),
        ]
        gen = LineageGenerator()
        html = gen.render_lineage_html(nodes)
        assert "<!DOCTYPE html>" in html
        assert "d3.v7.min.js" in html
        assert "C001" in html

    def test_export_lineage_csv(self):
        """Test CSV export."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 1, 1), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="his",
                timestamp=datetime(2024, 6, 1), parent_node_id="n1",
            ),
        ]
        gen = LineageGenerator()
        csv = gen.export_lineage_csv(nodes)
        lines = csv.split("\n")
        assert lines[0] == "node_id,code,version,source,timestamp,parent_node_id"
        assert "n1" in lines[1]
        assert "n2" in lines[2]

    def test_generate_flycheck_exhibit(self):
        """Test ZIP exhibit generation."""
        drift = DriftRecord(
            drift_type="added",
            code="EXHIBIT001",
            his_value=None,
            catalog_value="new",
            level="info",
        )
        gen = LineageGenerator(storage_service=None)
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = gen.generate_flycheck_exhibit(drift, Path(tmpdir))
            assert output_path.exists()
            assert output_path.suffix == ".zip"
            with zipfile.ZipFile(output_path, 'r') as zf:
                names = zf.namelist()
                assert "lineage.json" in names
                assert "report.html" in names
                assert "metadata.json" in names
                assert "audit.jsonl" in names