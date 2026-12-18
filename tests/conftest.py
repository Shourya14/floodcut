from pathlib import Path

import pytest

from floodcut.io import load_network, load_scenarios
from floodcut.models import (Catchment, Drain, DrainageNetwork, Junction, NetworkMetadata, Outfall)

DATA = Path(__file__).resolve().parents[1] / "data" / "simulated"


# sim_network(): Sim network for this part of the FloodCut workflow.
@pytest.fixture(scope="session")
def sim_network():
    return load_network(DATA / "mumbai_sim_network.json")


# sim_scenarios(): Sim scenarios for this part of the FloodCut workflow.
@pytest.fixture(scope="session")
def sim_scenarios():
    return load_scenarios(DATA / "rainfall_scenarios.json")


# make_network(): Make network for this part of the FloodCut workflow.
def make_network(junction_ids, drains, catchments, outfalls, simulated=True) -> DrainageNetwork:
    """Tiny hand-built networks for tests. drains: (id, from, to, cap[, factor])."""
    net = DrainageNetwork(metadata=NetworkMetadata(name="test", is_simulated=simulated, source="test"))
    # Iterate through the relevant items and update the accumulated result.
    for j in junction_ids:
        net.junctions[j] = Junction(j, j, 19.0, 72.85)
    # Iterate through the relevant items and update the accumulated result.
    for d in drains:
        did, a, b, cap, *rest = d
        net.drains[did] = Drain(did, a, b, cap, *(rest[:1] or [1.0]))
    # Iterate through the relevant items and update the accumulated result.
    for cid, jid, area, c in catchments:
        net.catchments[cid] = Catchment(cid, cid, jid, area, c)
    # Iterate through the relevant items and update the accumulated result.
    for jid, cap in outfalls:
        net.outfalls[jid] = Outfall(jid, jid, cap)
    return net
