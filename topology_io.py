"""Topology import / export helpers that do not depend on any user interface.

These were previously methods of the Tkinter GUI. They only parse and serialise
data: validation of the graph itself stays in topology.apply_topology().
"""

from __future__ import annotations

import csv
import io
import math

import topology as topo

DEFAULT_ENTRY_NAMES = ("Internet", "GatewayA", "GatewayB")


def generated_positions(nodes) -> dict[str, list[float]]:
    """Lay nodes out on a circle when an import carries no coordinates."""
    nodes = list(nodes)
    count = len(nodes)
    if count == 1:
        return {nodes[0]: [0.5, 0.5]}
    return {
        node: [0.5 + 0.42 * math.cos(2 * math.pi * i / count),
               0.5 + 0.42 * math.sin(2 * math.pi * i / count)]
        for i, node in enumerate(nodes)
    }


def topology_payload() -> dict:
    """The active topology in the JSON shape used for export and import."""
    return {
        "network": topo.NETWORK,
        "positions": {node: list(point) for node, point in topo.POSITIONS.items()},
        "entry_nodes": topo.ENTRY_NODES,
        "real_asset": topo.REAL_ASSET,
        "eligible_decoys": topo.ELIGIBLE_DECOYS,
    }


def payload_from_json(payload):
    """Parse untrusted JSON into apply_topology() arguments without touching active state."""
    if not isinstance(payload, dict) or not isinstance(payload.get("network"), dict):
        raise ValueError("JSON must contain a 'network' object mapping node names to neighbor lists.")
    raw_network = payload["network"]
    if not raw_network:
        raise ValueError("The network must contain at least one node.")
    network = {}
    for node, neighbors in raw_network.items():
        if not isinstance(node, str) or not node.strip():
            raise ValueError("Every node name must be a non-empty string.")
        if not isinstance(neighbors, list):
            raise ValueError(f"Neighbors for {node!r} must be a JSON list.")
        if any(not isinstance(n, str) or not n.strip() for n in neighbors):
            raise ValueError(f"Every neighbor of {node!r} must be a non-empty string node name.")
        network[node] = list(neighbors)
    nodes = list(network)
    goal = payload.get("real_asset", "RealAsset" if "RealAsset" in network else nodes[-1])
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("real_asset must be a non-empty node name.")
    entries = payload.get("entry_nodes")
    if entries is None:
        entries = [n for n in DEFAULT_ENTRY_NAMES if n in network]
        if not entries:
            entries = [n for n in nodes if n != goal][:1]
    if not isinstance(entries, list) or any(not isinstance(n, str) or not n.strip() for n in entries):
        raise ValueError("entry_nodes must be a list of non-empty node names.")
    raw_positions = payload.get("positions")
    if raw_positions is not None and not isinstance(raw_positions, dict):
        raise ValueError("positions must be an object mapping node names to [x, y] coordinates.")
    generated = generated_positions(nodes)
    positions = {node: raw_positions.get(node, generated[node]) if raw_positions else generated[node]
                 for node in nodes}
    eligible = payload.get("eligible_decoys")
    if eligible is None:
        eligible = [n for n in nodes if n not in set(entries) and n != goal]
    if not isinstance(eligible, list) or any(not isinstance(n, str) or not n.strip() for n in eligible):
        raise ValueError("eligible_decoys must be a list of non-empty node names.")
    return network, positions, entries, goal, eligible


def payload_from_csv(text: str):
    """Parse a 'source,target' edge list (one undirected edge per row)."""
    network: dict[str, list[str]] = {}
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""))
    if not reader.fieldnames:
        raise ValueError("CSV must have headers 'source,target'.")
    fields = {name.strip().lower(): name for name in reader.fieldnames}
    if "source" not in fields or "target" not in fields:
        raise ValueError("CSV must have headers 'source,target'. Each row represents one undirected edge.")
    for row in reader:
        a = (row.get(fields["source"]) or "").strip()
        b = (row.get(fields["target"]) or "").strip()
        if not a or not b:
            continue
        network.setdefault(a, [])
        network.setdefault(b, [])
        if b not in network[a]:
            network[a].append(b)
        if a not in network[b]:
            network[b].append(a)
    if not network:
        raise ValueError("CSV contains no valid edges.")
    nodes = list(network)
    goal = "RealAsset" if "RealAsset" in network else nodes[-1]
    entries = [n for n in DEFAULT_ENTRY_NAMES if n in network] or [n for n in nodes if n != goal][:1]
    eligible = [n for n in nodes if n not in set(entries) and n != goal]
    return network, generated_positions(nodes), entries, goal, eligible
