"""M5: Fly-check Evidence Generator - Lineage tracking with timestamped version graphs."""

from __future__ import annotations

import json
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Dict, Any, Literal

from pydantic import BaseModel

from ..models.schemas import (
    DriftRecord,
    LineageNode,
    InvestigationReport,
    LineageReport,
    LineageGraph,
)


class InvestigationReport(BaseModel):
    """飞检调查报告"""
    report_id: str
    drift_record: DriftRecord
    generated_at: datetime
    nodes: List[LineageNode]
    conclusion: str


class LineageReport(BaseModel):
    """Lineage报告"""
    report_id: str
    code: str
    generated_at: datetime
    nodes: List[LineageNode]
    format: Literal["json", "html", "csv"] = "json"


class LineageGraph(BaseModel):
    """Lineage图"""
    nodes: List[LineageNode]
    edges: List[Dict[str, str]]


class LineageGenerator:
    """Generates timestamped version lineage reports for fly-check evidence."""

    def __init__(self, storage_service=None):
        self.storage_service = storage_service

    def build_lineage_graph(
        self, code: str, start_date: date, end_date: date
    ) -> List[LineageNode]:
        """Build lineage graph for a code within a date range."""
        if self.storage_service is None:
            return []
        nodes = self.storage_service.query_lineage(code)
        filtered = []
        for node in nodes:
            if isinstance(node.timestamp, str):
                node_dt = datetime.fromisoformat(node.timestamp)
            else:
                node_dt = node.timestamp
            node_date = node_dt.date()
            if start_date <= node_date <= end_date:
                filtered.append(node)
        return filtered

    def build_cross_system_lineage(
        self, code: str, system_chain: List[str]
    ) -> List[LineageNode]:
        """Build multi-level cross-system lineage chain."""
        if self.storage_service is None:
            return []
        all_nodes = []
        for system in system_chain:
            nodes = self.storage_service.query_lineage(code)
            for node in nodes:
                if node.source == system:
                    all_nodes.append(node)
        return all_nodes

    def link_lineage_nodes(self, nodes: List[LineageNode]) -> LineageGraph:
        """Link lineage nodes into a graph structure."""
        edges = []
        sorted_nodes = sorted(nodes, key=lambda n: n.timestamp if isinstance(n.timestamp, datetime) else datetime.fromisoformat(n.timestamp))
        for i in range(len(sorted_nodes) - 1):
            current = sorted_nodes[i]
            next_node = sorted_nodes[i + 1]
            if next_node.parent_node_id == current.node_id or next_node.parent_node_id is None:
                edges.append({
                    "from": current.node_id,
                    "to": next_node.node_id,
                })
        return LineageGraph(nodes=nodes, edges=edges)

    def compute_first_occurrence(self, code: str, lineage_graph: LineageGraph) -> date:
        """Compute the first occurrence date of a code in the lineage."""
        if not lineage_graph.nodes:
            return date.today()
        oldest = min(
            lineage_graph.nodes,
            key=lambda n: n.timestamp if isinstance(n.timestamp, datetime) else datetime.fromisoformat(n.timestamp)
        )
        ts = oldest.timestamp if isinstance(oldest.timestamp, datetime) else datetime.fromisoformat(oldest.timestamp)
        return ts.date()

    def compute_drift_contribution(
        self, code: str, lineage_graph: LineageGraph
    ) -> float:
        """Compute the contribution of this code to overall drift (0.0-1.0)."""
        if not lineage_graph.nodes:
            return 0.0
        return 1.0 / len(lineage_graph.nodes)

    def generate_drift_investigation_report(
        self, drift_record: DriftRecord
    ) -> InvestigationReport:
        """Generate a fly-check investigation report for a drift record."""
        report_id = str(uuid.uuid4())
        nodes = []
        if self.storage_service is not None:
            nodes = self.storage_service.query_lineage(drift_record.code)

        conclusion = (
            f"漂移类型: {drift_record.drift_type} | "
            f"编码: {drift_record.code} | "
            f"HIS值: {drift_record.his_value} | "
            f"医保目录值: {drift_record.catalog_value} | "
            f"级别: {drift_record.level}"
        )
        return InvestigationReport(
            report_id=report_id,
            drift_record=drift_record,
            generated_at=datetime.now(),
            nodes=nodes,
            conclusion=conclusion,
        )

    def generate_settlement_lineage_report(
        self, settlement_id: str
    ) -> LineageReport:
        """Generate a lineage report for a settlement record."""
        report_id = str(uuid.uuid4())
        return LineageReport(
            report_id=report_id,
            code=settlement_id,
            generated_at=datetime.now(),
            nodes=[],
            format="json",
        )

    def export_lineage_json(self, code: str) -> dict:
        """Export lineage as structured JSON."""
        if self.storage_service is None:
            return {"code": code, "nodes": []}
        nodes = self.storage_service.query_lineage(code)
        return {
            "code": code,
            "nodes": [
                {
                    "node_id": n.node_id,
                    "code": n.code,
                    "version": n.version,
                    "source": n.source,
                    "timestamp": n.timestamp if isinstance(n.timestamp, str) else n.timestamp.isoformat(),
                    "parent_node_id": n.parent_node_id,
                }
                for n in nodes
            ],
        }

    def render_lineage_html(self, lineage_nodes: List[LineageNode]) -> str:
        """Render lineage nodes as D3.js directed graph HTML."""
        nodes_json = json.dumps([
            {
                "node_id": n.node_id,
                "code": n.code,
                "version": n.version,
                "source": n.source,
            }
            for n in lineage_nodes
        ])

        edges_json = json.dumps([
            {"from": lineage_nodes[i].node_id, "to": lineage_nodes[i + 1].node_id}
            for i in range(len(lineage_nodes) - 1)
        ])

        return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>医保编码版本血缘图谱</title>
    <script src="https://d3js.org/d3.v7.min.js"></script>
    <style>
        body {{ font-family: "Microsoft YaHei", Arial, sans-serif; margin: 0; padding: 20px; background: #f5f5f5; }}
        h1 {{ color: #333; }}
        #graph {{ width: 100%; height: 600px; border: 1px solid #ddd; background: #fff; border-radius: 8px; }}
        .node circle {{ stroke: #fff; stroke-width: 2px; }}
        .node text {{ font-size: 12px; }}
        .link {{ stroke: #999; stroke-opacity: 0.6; fill: none; }}
        .legend {{ margin-top: 10px; font-size: 14px; }}
        .legend span {{ margin-right: 15px; }}
    </style>
</head>
<body>
    <h1>医保编码版本血缘图谱</h1>
    <div id="graph"></div>
    <div class="legend">
        <span style="color:#4CAF50">● 医保目录</span>
        <span style="color:#2196F3">● HIS</span>
        <span style="color:#FF9800">● LIS</span>
    </div>
    <script>
        const nodes = {nodes_json};
        const links = {edges_json};

        const color_map = {{ "catalog": "#4CAF50", "his": "#2196F3", "lis": "#FF9800" }};

        const width = document.getElementById('graph').clientWidth || 800;
        const height = 600;

        const svg = d3.select("#graph")
            .append("svg")
            .attr("width", width)
            .attr("height", height)
            .append("g");

        const simulation = d3.forceSimulation(nodes)
            .force("link", d3.forceLink(links).id(d => d.node_id).distance(120))
            .force("charge", d3.forceManyBody().strength(-300))
            .force("center", d3.forceCenter(width / 2, height / 2));

        const link = svg.append("g")
            .selectAll("line")
            .data(links)
            .join("line")
            .attr("class", "link")
            .attr("stroke-width", 2);

        const node = svg.append("g")
            .selectAll("g")
            .data(nodes)
            .join("g")
            .attr("class", "node")
            .call(d3.drag()
                .on("start", (event, d) => {{
                    if (!event.active) simulation.alphaTarget(0.3).restart();
                    d.fx = d.x; d.fy = d.y;
                }})
                .on("drag", (event, d) => {{
                    d.fx = event.x; d.fy = event.y;
                }})
                .on("end", (event, d) => {{
                    if (!event.active) simulation.alphaTarget(0);
                    d.fx = null; d.fy = null;
                }}));

        node.append("circle")
            .attr("r", 12)
            .attr("fill", d => color_map[d.source] || "#999"));

        node.append("text")
            .attr("dx", 16)
            .attr("dy", ".35em")
            .text(d => d.code + " (" + d.version + ")");

        simulation.on("tick", () => {{
            link
                .attr("x1", d => d.source.x)
                .attr("y1", d => d.source.y)
                .attr("x2", d => d.target.x)
                .attr("y2", d => d.target.y);
            node.attr("transform", d => "translate(" + d.x + "," + d.y + ")");
        }});
    </script>
</body>
</html>"""

    def export_lineage_csv(self, lineage_nodes: List[LineageNode]) -> str:
        """Export lineage as CSV for Excel import."""
        lines = ["node_id,code,version,source,timestamp,parent_node_id"]
        for node in lineage_nodes:
            ts = node.timestamp if isinstance(node.timestamp, str) else node.timestamp.isoformat()
            lines.append(
                f"{node.node_id},{node.code},{node.version},{node.source},{ts},{node.parent_node_id or ''}"
            )
        return "\n".join(lines)

    def generate_flycheck_exhibit(
        self, drift_record: DriftRecord, output_dir: Path
    ) -> Path:
        """Generate a fly-check exhibit ZIP containing lineage JSON + report HTML + audit + metadata."""
        output_dir.mkdir(parents=True, exist_ok=True)
        exhibit_id = str(uuid.uuid4())[:8]
        zip_path = output_dir / f"exhibit_{exhibit_id}.zip"

        lineage_json = self.export_lineage_json(drift_record.code)
        nodes = []
        if self.storage_service is not None:
            nodes = self.storage_service.query_lineage(drift_record.code)
        html_content = self.render_lineage_html(nodes)

        metadata = {
            "exhibit_id": exhibit_id,
            "drift_code": drift_record.code,
            "drift_type": drift_record.drift_type,
            "level": drift_record.level,
            "generated_at": datetime.now().isoformat(),
            "files": ["lineage.json", "report.html", "metadata.json"],
        }

        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("lineage.json", json.dumps(lineage_json, indent=2, ensure_ascii=False))
            zf.writestr("report.html", html_content)
            zf.writestr("metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False))
            zf.writestr("audit.jsonl", "")

        return zip_path