"""Municipal Rheden records and an explicitly structural, undirected graph.

Features are loaded from the public ArcGIS services on demand. No engineering
interpretation is assigned to pipe diameter, elevation, or endpoint order.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from urllib.parse import urlencode
from urllib.request import urlopen
import networkx as nx

BASE = 'https://services3.arcgis.com/zi6uvGhzrY8amIBi/arcgis/rest/services/'
SERVICES = {'pipes': 'GB_Vrijv_leiding', 'manholes': 'GB_Rioolput'}


# _query(): Query for this part of the FloodCut workflow.
def _query(service, params):
    url = f'{BASE}{service}/FeatureServer/0/query?' + urlencode(params)
    with urlopen(url, timeout=90) as response:
        result = json.load(response)
    if 'error' in result:
        raise RuntimeError(f"ArcGIS error: {result['error']}")
    return result


# fetch_layer(): Fetch layer for this part of the FloodCut workflow.
def fetch_layer(kind):
    """Fetch all IDs then all features in bounded requests; reject partial results."""
    service = SERVICES[kind]
    ids = _query(service, {'where': '1=1', 'returnIdsOnly': 'true', 'f': 'json'}).get('objectIds')
    if ids is None:
        raise RuntimeError(f'No object ID list returned for {kind}')
    # get_batch(): Get batch for this part of the FloodCut workflow.
    def get_batch(batch):
        result = _query(service, {'objectIds': ','.join(map(str, batch)), 'outFields': '*',
                                  'outSR': 4326, 'returnGeometry': 'true', 'f': 'geojson'})
        if result.get('properties', {}).get('exceededTransferLimit'):
            raise RuntimeError(f'Truncated {kind} response')
        return result.get('features', [])
    batches = [ids[i:i + 150] for i in range(0, len(ids), 150)]
    with ThreadPoolExecutor(max_workers=4) as executor:
        features = [f for batch in executor.map(get_batch, batches) for f in batch]
    actual = [f.get('properties', {}).get('OBJECTID') for f in features]
    if len(actual) != len(ids) or set(actual) != set(ids):
        raise RuntimeError(f'Incomplete or changed {kind} snapshot: expected {len(ids)}, received {len(actual)}')
    return features


# valid_geometry(): Valid geometry for this part of the FloodCut workflow.
def valid_geometry(f, kind):
    g = f.get('geometry') or {}
    coords = g.get('coordinates')
    if kind == 'pipes':
        if g.get('type') == 'LineString':
            parts = [coords]
        elif g.get('type') == 'MultiLineString':
            parts = coords
        else:
            return False
        return bool(parts) and all(isinstance(p, list) and len(p) >= 2 and all(
            isinstance(x, list) and len(x) >= 2 and all(isinstance(n, (int, float)) for n in x[:2])
            for x in p) for p in parts)
    return g.get('type') == 'Point' and isinstance(coords, list) and len(coords) >= 2 and all(isinstance(n, (int, float)) for n in coords[:2])


# Class Network: groups the related data and operations used by this component.
@dataclass
class Network:
    pipes: dict
    manholes: dict
    graph: nx.MultiGraph
    unresolved: list
    invalid_pipes: int
    duplicate_manhole_ids: set


# build_network(): Build network for this part of the FloodCut workflow.
def build_network(pipes, manholes):
    # Duplicate municipal GUIDs are ambiguous and cannot safely be joined.
    counts = Counter(f.get('properties', {}).get('OBJECT_GUID') for f in manholes if f.get('properties', {}).get('OBJECT_GUID'))
    duplicates = {k for k, v in counts.items() if v != 1}
    mh = {f['properties']['OBJECT_GUID']: f for f in manholes
          if f.get('properties', {}).get('OBJECT_GUID') and f['properties']['OBJECT_GUID'] not in duplicates and valid_geometry(f, 'manholes')}
    graph = nx.MultiGraph()
    valid = {}
    unresolved = []
    invalid = 0
    # Iterate through the relevant items and update the accumulated result.
    for f in pipes:
        if not valid_geometry(f, 'pipes'):
            invalid += 1
            continue
        p = f.get('properties', {})
        # OBJECTID is unique per source layer; retain all original attributes.
        key = str(p.get('OBJECTID'))
        if key == 'None' or key in valid:
            raise ValueError('Missing or duplicate pipe OBJECTID')
        valid[key] = f
        a, b = p.get('BEGINPUT_ID'), p.get('EINDPUT_ID')
        if a not in mh or b not in mh:
            unresolved.append(key)
            continue
        graph.add_edge(a, b, key=key, pipe_id=key)
    return Network(valid, mh, graph, unresolved, invalid, duplicates)


# endpoint_summary(): Endpoint summary for this part of the FloodCut workflow.
def endpoint_summary(network):
    """Count endpoint references and unique IDs, distinguishing nulls from unmatched IDs."""
    endpoints = [f['properties'].get(name) for f in network.pipes.values()
                 for name in ('BEGINPUT_ID', 'EINDPUT_ID')]
    ids = {value for value in endpoints if value is not None and value != ''}
    return {'missing_references': sum(value is None or value == '' for value in endpoints),
            'matched_unique_ids': len(ids & network.manholes.keys()),
            'unmatched_unique_ids': len(ids - network.manholes.keys())}


# summary(): Summary for this part of the FloodCut workflow.
def summary(g):
    comps = list(nx.connected_components(g))
    return {'nodes': g.number_of_nodes(), 'edges': g.number_of_edges(),
            'components': len(comps), 'largest_component_nodes': max(map(len, comps), default=0)}


# structural_analysis(): Structural analysis for this part of the FloodCut workflow.
def structural_analysis(g):
    # NetworkX bridges correctly handles parallel edges in a MultiGraph.
    bridge_pairs = list(nx.bridges(g))
    bridge_ids = {str(k) for u, v in bridge_pairs for k in g[u][v]}
    articulation = set(nx.articulation_points(g))
    return bridge_ids, articulation


# simulate_failure(): Simulate failure for this part of the FloodCut workflow.
def simulate_failure(g, removed):
    requested = set(map(str, removed))
    before = list(nx.connected_components(g))
    after = g.copy()
    present = {str(k) for _, _, k in g.edges(keys=True)}
    unknown = requested - present
    if unknown:
        raise ValueError(f'Unknown or unconnected pipes: {sorted(unknown)}')
    after.remove_edges_from([(u, v, k) for u, v, k in g.edges(keys=True) if str(k) in requested])
    disconnected = set()
    # Iterate through the relevant items and update the accumulated result.
    for component in before:
        pieces = sorted(nx.connected_components(after.subgraph(component)), key=lambda s: (-len(s), min(map(str, s))))
        # Iterate through the relevant items and update the accumulated result.
        for piece in pieces[1:]:
            disconnected.update(piece)
    return after, disconnected
