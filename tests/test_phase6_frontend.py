"""Automated tests for Phase 6: Frontend and Visualization.

Verifies:
1. UI state and data loader caches.
2. Folium map generation and custom HTML legend.
3. Offline Matplotlib network graph fallback.
4. Rainfall trend and monthly distribution charts.
5. Flow comparison and repair strategy comparison charts.
6. Backend integration for failure simulations and repair optimization.
7. CLI entry point for dashboard argument parsing.
8. Provenance audit integrity across frontend helpers.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import pytest

from floodcut.failure import _apply_failures, enumerate_failures
from floodcut.graph import build_flow_network
from floodcut.maxflow import analyze
from floodcut.models import DrainageNetwork, NetworkMetadata, RainfallScenario
from floodcut.provenance import REAL, SYNTHETIC, base_category
from floodcut.rainfall_loader import load_synthetic_fixture
from floodcut.repair import compare_strategies
from floodcut.ui.charts import (
    plot_flow_comparison,
    plot_monthly_distribution,
    plot_rainfall_trends,
    plot_strategy_comparison,
)
from floodcut.ui.map_view import (
    build_mumbai_folium_map,
    plot_drainage_network_schematic,
    plot_offline_drainage_graph,
)
from floodcut.ui.state import (
    get_drainage_network,
    get_hotspot_layer,
    get_imd_grid_layer,
    get_rainfall_dataset,
    get_scenarios,
)


# ---------------------------------------------------------------------------
# 1. State and Data Loader Tests
# ---------------------------------------------------------------------------

# Class TestUIStateLoaders: groups the related data and operations used by this component.
class TestUIStateLoaders:
    # Test get drainage network returns valid network: checks the expected behavior and catches regressions.
    def test_get_drainage_network_returns_valid_network(self):
        net = get_drainage_network()
        assert isinstance(net, DrainageNetwork)
        assert len(net.junctions) == 14
        assert len(net.drains) == 14
        assert net.metadata.is_simulated is True

    # Test get scenarios returns standard scenarios: checks the expected behavior and catches regressions.
    def test_get_scenarios_returns_standard_scenarios(self):
        scenarios = get_scenarios()
        assert isinstance(scenarios, dict)
        assert "design" in scenarios
        assert "extreme" in scenarios
        assert scenarios["design"].intensity_mm_h == 50.0

    # Test get rainfall dataset returns dataset and bool: checks the expected behavior and catches regressions.
    def test_get_rainfall_dataset_returns_dataset_and_bool(self):
        ds, is_real = get_rainfall_dataset()
        assert ds is not None
        assert len(ds.records) > 0
        assert isinstance(is_real, bool)

    # Test get imd grid layer has provenance: checks the expected behavior and catches regressions.
    def test_get_imd_grid_layer_has_provenance(self):
        layer = get_imd_grid_layer()
        assert len(layer.points) >= 1
        assert layer.points[0].provenance == "REAL:IMD_GRID"

    # Test get hotspot layer has provenance: checks the expected behavior and catches regressions.
    def test_get_hotspot_layer_has_provenance(self):
        layer = get_hotspot_layer()
        assert len(layer.points) >= 5
        assert all(p.provenance == "DERIVED:GEOCODED" for p in layer.points)

    # Test network metadata can carry verified provenance: checks the expected behavior and catches regressions.
    def test_network_metadata_can_carry_verified_provenance(self):
        metadata = NetworkMetadata(
            name="Verified municipal drainage",
            is_simulated=False,
            source="Published BMC GIS",
            provenance="REAL:BMC_OFFICIAL",
        )
        assert metadata.provenance == "REAL:BMC_OFFICIAL"


# ---------------------------------------------------------------------------
# 2. Map and Graph Generation Tests
# ---------------------------------------------------------------------------

# Class TestMapView: groups the related data and operations used by this component.
class TestMapView:
    # Test build mumbai folium map: checks the expected behavior and catches regressions.
    def test_build_mumbai_folium_map(self):
        net = get_drainage_network()
        imd_grid = get_imd_grid_layer()
        hotspots = get_hotspot_layer()

        m = build_mumbai_folium_map(
            net,
            imd_grid,
            hotspots,
            show_drains=True,
            show_hotspots=True,
            show_imd_grid=True,
            flow_result=analyze(
                net, build_flow_network(net, get_scenarios()["design"]),
                cross_check=False,
            ),
        )
        assert m is not None
        html_str = m.get_root().render()
        assert "FloodCut Map Legend" in html_str
        assert "REAL" in html_str
        assert "SYNTHETIC" in html_str
        assert "DERIVED" in html_str
        assert "minimum-cut bottleneck" in html_str
        assert "REAL" in html_str
        assert "rainfall grid-cell centre only" in html_str
        assert "▶" in html_str

    # Test build map layer toggles: checks the expected behavior and catches regressions.
    def test_build_map_layer_toggles(self):
        net = get_drainage_network()
        imd_grid = get_imd_grid_layer()
        hotspots = get_hotspot_layer()

        # Should render even with all layers toggled off
        m = build_mumbai_folium_map(
            net,
            imd_grid,
            hotspots,
            show_drains=False,
            show_hotspots=False,
            show_imd_grid=False,
        )
        assert m is not None

    # Test plot offline drainage graph: checks the expected behavior and catches regressions.
    def test_plot_offline_drainage_graph(self):
        net = get_drainage_network()
        flow_result = analyze(
            net, build_flow_network(net, get_scenarios()["design"]),
            cross_check=False,
        )
        fig = plot_offline_drainage_graph(net, flow_result=flow_result)
        assert isinstance(fig, plt.Figure)
        assert "min-cut bottlenecks" in fig.axes[0].get_title()
        assert any("D" in text.get_text() and "/" in text.get_text()
                   for text in fig.axes[0].texts)
        plt.close(fig)

    # Test offline graph highlights repaired drains: checks the expected behavior and catches regressions.
    def test_offline_graph_highlights_repaired_drains(self):
        net = get_drainage_network()
        flow_result = analyze(
            net, build_flow_network(net, get_scenarios()["design"]),
            cross_check=False,
        )
        fig = plot_offline_drainage_graph(
            net,
            flow_result=flow_result,
            highlight_drain_ids=["D04"],
        )
        legend_labels = [item.get_text() for item in fig.axes[0].get_legend().get_texts()]
        edge_labels = [item.get_text() for item in fig.axes[0].texts]
        assert "Restored by selected repair plan" in legend_labels
        assert any(label.startswith("D04 ") and "restored" in label
                   for label in edge_labels)
        plt.close(fig)

    # Test plot drainage network schematic integrates geo layers: checks the expected behavior and catches regressions.
    def test_plot_drainage_network_schematic_integrates_geo_layers(self):
        net = get_drainage_network()
        flow_result = analyze(
            net, build_flow_network(net, get_scenarios()["design"]),
            cross_check=False,
        )
        fig = plot_drainage_network_schematic(
            net,
            get_imd_grid_layer(),
            get_hotspot_layer(),
            flow_result=flow_result,
        )
        legend = fig.axes[0].get_legend()
        text = "\n".join(
            [fig.axes[0].get_title()]
            + [item.get_text() for item in fig.axes[0].texts]
            + [item.get_text() for item in legend.get_texts()]
        )
        assert "REAL:IMD_GRID" in text
        assert "DERIVED:GEOCODED" in text
        assert "SYNTHETIC" in text
        assert "Model min-cut bottleneck" in text
        assert "D01" in text
        plt.close(fig)


# ---------------------------------------------------------------------------
# 3. Chart Generation Tests
# ---------------------------------------------------------------------------

# Class TestUICharts: groups the related data and operations used by this component.
class TestUICharts:
    # Test plot rainfall trends: checks the expected behavior and catches regressions.
    def test_plot_rainfall_trends(self):
        ds = load_synthetic_fixture()
        fig = plot_rainfall_trends(ds, (2005, 2007))
        assert isinstance(fig, plt.Figure)
        plt.close(fig)

    # Test plot monthly distribution: checks the expected behavior and catches regressions.
    def test_plot_monthly_distribution(self):
        ds = load_synthetic_fixture()
        fig = plot_monthly_distribution(ds, 2005)
        assert isinstance(fig, plt.Figure)
        plt.close(fig)

    # Test plot flow comparison: checks the expected behavior and catches regressions.
    def test_plot_flow_comparison(self):
        net = get_drainage_network()
        sc = get_scenarios()["design"]
        fn = build_flow_network(net, sc)
        base_res = analyze(net, fn)

        # Failure run
        failed_net = _apply_failures(net, ["D06"])
        fn_fail = build_flow_network(failed_net, sc)
        fail_res = analyze(failed_net, fn_fail)

        fig = plot_flow_comparison(base_res, fail_res, modified_label="Failure D06")
        assert isinstance(fig, plt.Figure)
        plt.close(fig)

    # Test plot strategy comparison: checks the expected behavior and catches regressions.
    def test_plot_strategy_comparison(self):
        net = get_drainage_network()
        sc = get_scenarios()["design"]
        report = compare_strategies(net, sc, budget=25.0, run_exhaustive=True)
        fig = plot_strategy_comparison(report)
        assert isinstance(fig, plt.Figure)
        plt.close(fig)


# ---------------------------------------------------------------------------
# 4. Backend-to-Frontend Algorithm Integration
# ---------------------------------------------------------------------------

# Class TestAlgorithmIntegration: groups the related data and operations used by this component.
class TestAlgorithmIntegration:
    # Test failure simulation execution: checks the expected behavior and catches regressions.
    def test_failure_simulation_execution(self):
        net = get_drainage_network()
        sc = get_scenarios()["design"]
        base_fn = build_flow_network(net, sc)
        base_res = analyze(net, base_fn)

        # Block D08a
        fail_net = _apply_failures(net, ["D08a"])
        fail_fn = build_flow_network(fail_net, sc)
        fail_res = analyze(fail_net, fail_fn)

        assert fail_res.total_overflow_m3s > base_res.total_overflow_m3s
        assert fail_res.max_flow_m3s < base_res.max_flow_m3s

    # Test worst case k enumeration: checks the expected behavior and catches regressions.
    def test_worst_case_k_enumeration(self):
        net = get_drainage_network()
        sc = get_scenarios()["design"]
        summary = enumerate_failures(net, sc, k_max=1)
        wc = summary.worst_case(1)
        assert wc is not None
        assert wc.total_overflow_m3s >= summary.base_overflow_m3s

    # Test repair optimization execution: checks the expected behavior and catches regressions.
    def test_repair_optimization_execution(self):
        net = get_drainage_network()
        sc = get_scenarios()["design"]
        report = compare_strategies(net, sc, budget=30.0, run_exhaustive=True)
        assert "greedy" in report.plans
        assert "exhaustive" in report.plans
        assert report.plans["greedy"].overflow_reduction_m3s >= 0.0


# ---------------------------------------------------------------------------
# 5. CLI Integration
# ---------------------------------------------------------------------------

# Class TestCLIAppIntegration: groups the related data and operations used by this component.
class TestCLIAppIntegration:
    # Test cli app parser help: checks the expected behavior and catches regressions.
    def test_cli_app_parser_help(self):
        from floodcut.cli import main
        # Trigger help flag check
        with pytest.raises(SystemExit) as excinfo:
            main(["app", "--help"])
        assert excinfo.value.code == 0

    # Test cli dashboard parser help: checks the expected behavior and catches regressions.
    def test_cli_dashboard_parser_help(self):
        from floodcut.cli import main
        with pytest.raises(SystemExit) as excinfo:
            main(["dashboard", "--help"])
        assert excinfo.value.code == 0
