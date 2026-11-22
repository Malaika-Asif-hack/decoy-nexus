"""
TopologyDraft: an editable topology that knows nothing about Tkinter, so every
editing rule can be unit-tested without a display.
"""

from __future__ import annotations

import topology as topo


class TopologyDraft:
    """
    An editable topology draft that knows nothing about Tkinter, so every rule
    can be unit-tested. The builder window edits a draft; `to_topology()` yields
    exactly the argument tuple that apply_topology() / _commit_topology() expect,
    so validation is not duplicated here.
    """

    def __init__(self):
        self.positions: dict[str, tuple[float, float]] = {}
        self.edges: set[frozenset] = set()
        self.entries: list[str] = []
        self.asset: str | None = None

    @classmethod
    def from_active(cls) -> "TopologyDraft":
        """Start from the topology currently loaded in the simulator."""
        draft = cls()
        for node, point in topo.POSITIONS.items():
            draft.positions[node] = (float(point[0]), float(point[1]))
        for node, neighbors in topo.NETWORK.items():
            for neighbor in neighbors:
                draft.edges.add(frozenset((node, neighbor)))
        draft.entries = list(topo.ENTRY_NODES)
        draft.asset = topo.REAL_ASSET
        return draft

    @property
    def nodes(self) -> list[str]:
        return sorted(self.positions)

    def _require(self, name: str) -> None:
        if name not in self.positions:
            raise ValueError(f"Unknown node {name!r}.")

    def next_default_name(self) -> str:
        i = 1
        while f"Node{i}" in self.positions:
            i += 1
        return f"Node{i}"

    def add_node(self, name: str, x: float, y: float) -> str:
        name = (name or "").strip()
        if not name:
            raise ValueError("Node name cannot be empty.")
        if name in self.positions:
            raise ValueError(f"Node {name!r} already exists.")
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("Position must be inside the canvas.")
        self.positions[name] = (float(x), float(y))
        return name

    def remove_node(self, name: str) -> None:
        self._require(name)
        del self.positions[name]
        self.edges = {edge for edge in self.edges if name not in edge}
        if name in self.entries:
            self.entries.remove(name)
        if self.asset == name:
            self.asset = None

    def toggle_edge(self, a: str, b: str) -> bool:
        """Connect or disconnect two nodes. Returns True if they are now connected."""
        self._require(a)
        self._require(b)
        if a == b:
            raise ValueError("A node cannot connect to itself.")
        edge = frozenset((a, b))
        if edge in self.edges:
            self.edges.remove(edge)
            return False
        self.edges.add(edge)
        return True

    def toggle_entry(self, name: str) -> bool:
        self._require(name)
        if name == self.asset:
            raise ValueError("The real asset cannot also be an entry point.")
        if name in self.entries:
            self.entries.remove(name)
            return False
        self.entries.append(name)
        return True

    def set_asset(self, name: str) -> None:
        self._require(name)
        if name in self.entries:
            self.entries.remove(name)
        self.asset = name

    def clear(self) -> None:
        self.positions.clear()
        self.edges.clear()
        self.entries.clear()
        self.asset = None

    def warnings(self) -> list[str]:
        """Non-fatal problems worth telling the user about before applying."""
        found = []
        if self.asset is None:
            found.append("No real asset chosen.")
        if not self.entries:
            found.append("No entry point chosen.")
        if self.asset is not None:
            reachable, stack = {self.asset}, [self.asset]
            while stack:
                node = stack.pop()
                for edge in self.edges:
                    if node in edge:
                        (other,) = edge - {node}
                        if other not in reachable:
                            reachable.add(other)
                            stack.append(other)
            for entry in self.entries:
                if entry not in reachable:
                    found.append(f"Entry {entry!r} has no path to the real asset (it will always end as 'No route found').")
        eligible = [n for n in self.positions if n not in self.entries and n != self.asset]
        if self.positions and not eligible:
            found.append("No node is left that could hold a decoy.")
        return found

    def to_topology(self):
        """Return (network, positions, entries, asset, eligible) for apply_topology()."""
        if self.asset is None:
            raise ValueError("Choose a real asset first (select a node, then 'Set as real asset').")
        if not self.entries:
            raise ValueError("Choose at least one entry point (select a node, then 'Toggle entry point').")
        network = {node: [] for node in self.positions}
        for edge in self.edges:
            a, b = tuple(edge)
            network[a].append(b)
            network[b].append(a)
        network = {node: sorted(neighbors) for node, neighbors in network.items()}
        positions = {node: [x, y] for node, (x, y) in self.positions.items()}
        eligible = [n for n in self.nodes if n not in set(self.entries) and n != self.asset]
        return network, positions, list(self.entries), self.asset, eligible
