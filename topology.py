"""
Network topology: the active graph, its validation, and generators.

The topology is *global, swappable state* (the GUI can import, edit or build a
network at runtime). Other modules must therefore read it as `topology.NETWORK`
etc. instead of `from topology import NETWORK`, which would go stale after
apply_topology() rebinds the names. `VERSION` increases on every change and is
part of every evaluation-cache key.
"""

from __future__ import annotations

import copy
import math
import random
from collections import deque
from typing import Callable

# ---- default scenario ------------------------------------------------------
REAL_ASSET = "RealAsset"
ENTRY_NODES = ["Internet", "GatewayA", "GatewayB"]

NETWORK = {
    "Internet": ["GatewayA", "GatewayB"],
    "GatewayA": ["Internet", "WebServer", "Workstation"],
    "GatewayB": ["Internet", "ResearchNode", "Application"],
    "WebServer": ["GatewayA", "Database", "FileServer"],
    "Workstation": ["GatewayA", "Database", "Application"],
    "ResearchNode": ["GatewayB", "FileServer", "CustomerRecords"],
    "FileServer": ["WebServer", "ResearchNode", "Database", "RealAsset"],
    "Database": ["WebServer", "Workstation", "FileServer", "CustomerRecords"],
    "Application": ["Workstation", "GatewayB", "CustomerRecords"],
    "CustomerRecords": ["ResearchNode", "Database", "Application", "RealAsset"],
    "RealAsset": ["FileServer", "CustomerRecords"],
}

POSITIONS = {
    "Internet": (0.50, 0.08),
    "GatewayA": (0.25, 0.24),
    "GatewayB": (0.75, 0.24),
    "WebServer": (0.12, 0.43),
    "Workstation": (0.36, 0.43),
    "ResearchNode": (0.64, 0.43),
    "Application": (0.88, 0.43),
    "Database": (0.28, 0.64),
    "FileServer": (0.52, 0.64),
    "CustomerRecords": (0.78, 0.64),
    "RealAsset": (0.52, 0.86),
}

ELIGIBLE_DECOYS = [
    "WebServer", "Workstation", "ResearchNode", "Application",
    "Database", "FileServer", "CustomerRecords",
]


VERSION = 0
_listeners: list[Callable[[], None]] = []


def add_change_listener(callback: Callable[[], None]) -> None:
    """Register a function to call whenever the topology is replaced."""
    _listeners.append(callback)


def shortest_distances_to_goal(goal: str) -> dict[str, int]:
    """Calculate shortest unweighted distances to goal for the current graph."""
    if goal not in NETWORK:
        raise ValueError(f"Goal node {goal!r} is not in the network.")
    distances = {goal: 0}
    queue = deque([goal])
    while queue:
        node = queue.popleft()
        for neighbor in NETWORK.get(node, []):
            if neighbor not in distances:
                distances[neighbor] = distances[node] + 1
                queue.append(neighbor)
    return distances


def validate_topology(network, positions, entry_nodes, real_asset, eligible_decoys):
    """Validate a simple undirected graph and its display/scenario metadata."""
    if not isinstance(network, dict) or not network:
        raise ValueError("Network must be a non-empty JSON object of node-to-neighbor lists.")
    nodes = set(network)
    if any(not isinstance(n, str) or not n.strip() for n in nodes):
        raise ValueError("Every node must have a non-empty string name.")
    for node, neighbors in network.items():
        if not isinstance(neighbors, list):
            raise ValueError(f"Neighbors for {node!r} must be a list.")
        if any(not isinstance(neighbor, str) or not neighbor.strip() for neighbor in neighbors):
            raise ValueError(f"Neighbors for {node!r} must be non-empty string node names.")
        if len(neighbors) != len(set(neighbors)):
            raise ValueError(f"Node {node!r} contains duplicate neighbors.")
        for neighbor in neighbors:
            if neighbor not in nodes:
                raise ValueError(f"Edge {node!r} -> {neighbor!r} refers to an unknown node.")
            if neighbor == node:
                raise ValueError(f"Self-loops are not supported ({node!r}).")
            if node not in network.get(neighbor, []):
                raise ValueError(f"Edge {node!r} -- {neighbor!r} must be listed in both directions.")
    if real_asset not in nodes:
        raise ValueError("The real asset must be a node in the network.")
    if not isinstance(entry_nodes, list) or not entry_nodes or any(
            not isinstance(node, str) or node not in nodes for node in entry_nodes):
        raise ValueError("Every entry point must be a valid node in the network.")
    if real_asset in entry_nodes:
        raise ValueError("The real asset cannot also be an entry point.")
    if len(set(entry_nodes)) != len(entry_nodes):
        raise ValueError("Entry points must be unique.")
    if not isinstance(eligible_decoys, list) or any(
            not isinstance(node, str) or node not in nodes for node in eligible_decoys):
        raise ValueError("Every eligible decoy node must be a valid node in the network.")
    if real_asset in eligible_decoys or set(entry_nodes) & set(eligible_decoys):
        raise ValueError("Entry points and the real asset cannot be eligible decoys.")
    if not isinstance(positions, dict):
        raise ValueError("Positions must be an object mapping nodes to coordinates.")
    if any(node not in positions for node in nodes):
        raise ValueError("Every node needs a position.")
    for node in nodes:
        point = positions[node]
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError(f"Position for {node!r} must be [x, y].")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(v) and 0 <= v <= 1 for v in point):
            raise ValueError(f"Position for {node!r} must use finite normalized x/y values from 0 to 1.")
    if not eligible_decoys:
        raise ValueError("At least one eligible decoy node is required.")
    return True


def apply_topology(network, positions, entry_nodes, real_asset, eligible_decoys):
    """Validate and apply topology metadata, then rebuild graph-dependent state."""
    global NETWORK, POSITIONS, ENTRY_NODES, REAL_ASSET, ELIGIBLE_DECOYS, HEURISTIC, VERSION
    normalized = {str(n): list(dict.fromkeys(neighbors)) for n, neighbors in network.items()}
    pos = {str(n): tuple(positions[n]) for n in normalized}
    entries = list(entry_nodes)
    eligible = list(eligible_decoys)
    validate_topology(normalized, pos, entries, real_asset, eligible)
    NETWORK = normalized
    POSITIONS = pos
    ENTRY_NODES = entries
    REAL_ASSET = real_asset
    ELIGIBLE_DECOYS = eligible
    HEURISTIC = shortest_distances_to_goal(REAL_ASSET)
    VERSION += 1                  # part of every evaluation-cache key
    for listener in _listeners:   # e.g. the evaluation cache drops entries of the old graph
        listener()


def snapshot_topology():
    """Return a copy of the active topology so it can be restored later."""
    return (copy.deepcopy(NETWORK), dict(POSITIONS), list(ENTRY_NODES),
            REAL_ASSET, list(ELIGIBLE_DECOYS))




HEURISTIC = shortest_distances_to_goal(REAL_ASSET)


def generate_random_topology(n_nodes: int = 14, seed: int = 1,
                             extra_edge_factor: float = 0.6, asset_links: int = 3):
    """
    Build a connected random network (Internet -> 2 gateways -> hosts -> asset)
    so the optimisers can be tested on search spaces where exhaustive search is
    no longer trivial. Returns arguments for apply_topology().
    """
    if n_nodes < 7:
        raise ValueError("Random topologies need at least 7 nodes.")
    rng = random.Random(seed)
    gateways = ["GatewayA", "GatewayB"]
    hosts = [f"Host{i:02d}" for i in range(1, n_nodes - 3)]
    adj: dict[str, set[str]] = {n: set() for n in ["Internet", *gateways, *hosts, "RealAsset"]}

    def link(a, b):
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    link("Internet", "GatewayA")
    link("Internet", "GatewayB")
    pool = list(gateways)
    for host in hosts:                       # random tree guarantees connectivity
        link(host, rng.choice(pool))
        pool.append(host)
    for gw in gateways:                      # no dead-end gateway
        if not any(n in hosts for n in adj[gw]):
            link(gw, rng.choice(hosts))
    inner = gateways + hosts
    for _ in range(int(len(hosts) * extra_edge_factor)):
        a, b = rng.sample(inner, 2)
        link(a, b)
    for host in rng.sample(hosts, rng.randint(2, min(max(asset_links, 2), len(hosts)))):
        link("RealAsset", host)

    # Layout: rows by BFS depth from the Internet, asset pinned to the bottom.
    depth = {"Internet": 0}
    queue = deque(["Internet"])
    while queue:
        node = queue.popleft()
        for nb in adj[node]:
            if nb not in depth:
                depth[nb] = depth[node] + 1
                queue.append(nb)
    levels: dict[int, list[str]] = {}
    for node in sorted(adj):
        if node != "RealAsset":
            levels.setdefault(depth[node], []).append(node)
    max_depth = max(levels)
    positions = {"RealAsset": (0.5, 0.95)}
    for d, nodes in levels.items():
        for i, node in enumerate(nodes):
            positions[node] = (0.08 + 0.84 * (i + 1) / (len(nodes) + 1),
                               0.06 + 0.82 * d / max(max_depth, 1))
    network = {n: sorted(nbs) for n, nbs in adj.items()}
    return network, positions, ["Internet", *gateways], "RealAsset", list(hosts)
