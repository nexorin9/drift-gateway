"""Tests for cross-system lineage (M5 extended)."""

from datetime import date, datetime

import pytest

from drift_gateway.models.schemas import LineageNode
from drift_gateway.core.lineage import LineageGenerator, LineageGraph


class MockStorageService:
    """Mock storage for testing cross-system lineage."""

    def __init__(self, nodes_by_system=None):
        self._nodes_by_system = nodes_by_system or {}

    def query_lineage(self, code: str):
        if code not in self._nodes_by_system:
            return []
        return self._nodes_by_system[code]


class TestCrossSystemLineage:
    """Test cross-system lineage building."""

    def test_build_cross_system_lineage_empty_storage(self):
        """Test cross-system lineage with no storage service."""
        gen = LineageGenerator(storage_service=None)
        result = gen.build_cross_system_lineage("TEST001", ["catalog", "his"])
        assert result == []

    def test_build_cross_system_lineage_single_system(self):
        """Test cross-system lineage with single system chain."""
        storage = MockStorageService({
            "C001": [
                LineageNode(
                    node_id="n1", code="C001", version="v1", source="catalog",
                    timestamp=datetime(2024, 1, 1), parent_node_id=None,
                ),
                LineageNode(
                    node_id="n2", code="C001", version="v2", source="catalog",
                    timestamp=datetime(2024, 6, 1), parent_node_id="n1",
                ),
            ]
        })
        gen = LineageGenerator(storage_service=storage)
        result = gen.build_cross_system_lineage("C001", ["catalog"])
        assert len(result) == 2
        assert all(n.source == "catalog" for n in result)

    def test_build_cross_system_lineage_multiple_systems(self):
        """Test cross-system lineage across multiple systems."""
        storage = MockStorageService({
            "C001": [
                LineageNode(
                    node_id="n1", code="C001", version="v1", source="catalog",
                    timestamp=datetime(2024, 1, 1), parent_node_id=None,
                ),
                LineageNode(
                    node_id="n2", code="C001", version="v1", source="his",
                    timestamp=datetime(2024, 2, 1), parent_node_id="n1",
                ),
                LineageNode(
                    node_id="n3", code="C001", version="v1", source="lis",
                    timestamp=datetime(2024, 3, 1), parent_node_id="n2",
                ),
            ]
        })
        gen = LineageGenerator(storage_service=storage)
        result = gen.build_cross_system_lineage("C001", ["catalog", "his", "lis"])
        assert len(result) == 3
        sources = [n.source for n in result]
        assert "catalog" in sources
        assert "his" in sources
        assert "lis" in sources

    def test_build_cross_system_lineage_filters_by_system(self):
        """Test that cross-system lineage filters correctly by system."""
        storage = MockStorageService({
            "C001": [
                LineageNode(
                    node_id="n1", code="C001", version="v1", source="catalog",
                    timestamp=datetime(2024, 1, 1), parent_node_id=None,
                ),
                LineageNode(
                    node_id="n2", code="C001", version="v1", source="his",
                    timestamp=datetime(2024, 2, 1), parent_node_id="n1",
                ),
                LineageNode(
                    node_id="n3", code="C001", version="v1", source="lis",
                    timestamp=datetime(2024, 3, 1), parent_node_id="n2",
                ),
            ]
        })
        gen = LineageGenerator(storage_service=storage)
        result = gen.build_cross_system_lineage("C001", ["catalog", "lis"])
        assert len(result) == 2
        sources = [n.source for n in result]
        assert "catalog" in sources
        assert "lis" in sources
        assert "his" not in sources

    def test_build_cross_system_lineage_missing_code(self):
        """Test cross-system lineage with non-existent code."""
        storage = MockStorageService({})
        gen = LineageGenerator(storage_service=storage)
        result = gen.build_cross_system_lineage("NONEXISTENT", ["catalog", "his"])
        assert result == []


class TestLinkLineageNodes:
    """Test linking lineage nodes into graph structures."""

    def test_link_lineage_nodes_empty(self):
        """Test linking with empty node list."""
        gen = LineageGenerator()
        graph = gen.link_lineage_nodes([])
        assert isinstance(graph, LineageGraph)
        assert len(graph.nodes) == 0
        assert len(graph.edges) == 0

    def test_link_lineage_nodes_single_node(self):
        """Test linking with single node."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 1, 1), parent_node_id=None,
            ),
        ]
        gen = LineageGenerator()
        graph = gen.link_lineage_nodes(nodes)
        assert len(graph.nodes) == 1
        assert len(graph.edges) == 0

    def test_link_lineage_nodes_chain(self):
        """Test linking nodes in chronological chain."""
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
        assert len(graph.nodes) == 3
        assert len(graph.edges) == 2

    def test_link_lineage_nodes_same_parent(self):
        """Test linking when multiple nodes share same parent.

        Note: link_lineage_nodes creates edges sequentially (each node → next node)
        only when next.parent_node_id == current.node_id OR next.parent_node_id is None.
        When siblings share the same parent, only the first edge is created.
        """
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 1, 1), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="his",
                timestamp=datetime(2024, 2, 1), parent_node_id="n1",
            ),
            LineageNode(
                node_id="n3", code="C001", version="v3", source="lis",
                timestamp=datetime(2024, 3, 1), parent_node_id="n1",
            ),
        ]
        gen = LineageGenerator()
        graph = gen.link_lineage_nodes(nodes)
        assert len(graph.nodes) == 3
        # n1→n2 edge: n2.parent=n1 == n1.node_id ✓
        # n2→n3 edge: n3.parent=n1 != n2.node_id, so no edge
        assert len(graph.edges) == 1
        assert graph.edges[0]["from"] == "n1"
        assert graph.edges[0]["to"] == "n2"

    def test_link_lineage_nodes_out_of_order(self):
        """Test linking nodes that are not in chronological order."""
        nodes = [
            LineageNode(
                node_id="n3", code="C001", version="v3", source="catalog",
                timestamp=datetime(2024, 12, 1), parent_node_id="n2",
            ),
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 1, 1), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="catalog",
                timestamp=datetime(2024, 6, 1), parent_node_id="n1",
            ),
        ]
        gen = LineageGenerator()
        graph = gen.link_lineage_nodes(nodes)
        assert len(graph.nodes) == 3
        assert len(graph.edges) == 2


class TestComputeFirstOccurrence:
    """Test first occurrence date computation."""

    def test_compute_first_occurrence_empty_graph(self):
        """Test first occurrence with empty graph."""
        gen = LineageGenerator()
        graph = LineageGraph(nodes=[], edges=[])
        result = gen.compute_first_occurrence("C001", graph)
        assert result == date.today()

    def test_compute_first_occurrence_single_node(self):
        """Test first occurrence with single node."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 6, 15), parent_node_id=None,
            ),
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        result = gen.compute_first_occurrence("C001", graph)
        assert result == date(2024, 6, 15)

    def test_compute_first_occurrence_multiple_nodes(self):
        """Test first occurrence with multiple nodes finds earliest."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime(2024, 6, 15), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="catalog",
                timestamp=datetime(2024, 3, 10), parent_node_id=None,
            ),
            LineageNode(
                node_id="n3", code="C001", version="v3", source="catalog",
                timestamp=datetime(2024, 12, 1), parent_node_id=None,
            ),
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        result = gen.compute_first_occurrence("C001", graph)
        assert result == date(2024, 3, 10)


class TestComputeDriftContribution:
    """Test drift contribution calculation."""

    def test_compute_drift_contribution_empty_graph(self):
        """Test drift contribution with empty graph."""
        gen = LineageGenerator()
        graph = LineageGraph(nodes=[], edges=[])
        result = gen.compute_drift_contribution("C001", graph)
        assert result == 0.0

    def test_compute_drift_contribution_single_node(self):
        """Test drift contribution with single node."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime.now(), parent_node_id=None,
            ),
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        result = gen.compute_drift_contribution("C001", graph)
        assert result == 1.0

    def test_compute_drift_contribution_multiple_nodes(self):
        """Test drift contribution with multiple nodes."""
        nodes = [
            LineageNode(
                node_id="n1", code="C001", version="v1", source="catalog",
                timestamp=datetime.now(), parent_node_id=None,
            ),
            LineageNode(
                node_id="n2", code="C001", version="v2", source="catalog",
                timestamp=datetime.now(), parent_node_id="n1",
            ),
            LineageNode(
                node_id="n3", code="C001", version="v3", source="catalog",
                timestamp=datetime.now(), parent_node_id="n2",
            ),
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        result = gen.compute_drift_contribution("C001", graph)
        assert abs(result - 1.0 / 3.0) < 0.001

    def test_compute_drift_contribution_range(self):
        """Test drift contribution is always in valid range."""
        nodes = [
            LineageNode(
                node_id=f"n{i}", code="C001", version=f"v{i}", source="catalog",
                timestamp=datetime.now(), parent_node_id=None,
            )
            for i in range(10)
        ]
        gen = LineageGenerator()
        graph = LineageGraph(nodes=nodes, edges=[])
        result = gen.compute_drift_contribution("C001", graph)
        assert 0.0 <= result <= 1.0
        assert result == 0.1