"""Attacker side: the (possibly imperfect) attacker model and the GBFS / A* search."""

from __future__ import annotations

import heapq
import itertools
import math
import random
from dataclasses import dataclass
from typing import Iterable

import topology as topo


# ---------------------------------------------------------------------------
# Attacker model
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AttackerModel:
    """
    Describes how imperfect the attacker is.

    The default (all zeros) reproduces the original deterministic attacker that
    knows the exact distance to the real asset. Realistic settings:

    noise        std-dev of Gaussian error added to the attacker's belief about
                 each node's distance to the goal. With a perfect heuristic
                 GBFS and A* behave almost identically; noise separates them.
    detect_prob  probability that the attacker recognises a given decoy as fake
                 and refuses to touch it (honeypot fidelity).
    lure         how much closer to the goal a decoy *looks* (honeypots are
                 bait: they advertise juicy services).
    trials       Monte Carlo repetitions (only used when noise/detect > 0).
    seed         base seed so every experiment is reproducible.
    """
    noise: float = 0.0
    detect_prob: float = 0.0
    lure: float = 0.0
    trials: int = 1
    seed: int = 0

    def __post_init__(self) -> None:
        # An invalid model can no longer exist: every construction site is checked.
        self.validate()

    def validate(self) -> "AttackerModel":
        # math.isfinite also rejects NaN / inf, which slip past plain `< 0` comparisons.
        if not math.isfinite(self.noise) or self.noise < 0:
            raise ValueError("Heuristic noise must be a finite number >= 0.")
        if not math.isfinite(self.detect_prob) or not 0.0 <= self.detect_prob <= 1.0:
            raise ValueError("Detection probability must be between 0 and 1.")
        if not math.isfinite(self.lure) or self.lure < 0:
            raise ValueError("Lure must be a finite number >= 0.")
        if not isinstance(self.trials, int) or self.trials < 1:
            raise ValueError("Trials must be a positive integer.")
        return self

    @property
    def stochastic(self) -> bool:
        return self.noise > 0 or self.detect_prob > 0

    @property
    def n_trials(self) -> int:
        return self.trials if self.stochastic else 1


DEFAULT_MODEL = AttackerModel()


def describe_model(model: AttackerModel) -> str:
    if not model.stochastic and model.lure == 0:
        return "perfect-knowledge attacker (deterministic)"
    return (f"noise={model.noise:g}, detect={model.detect_prob:g}, lure={model.lure:g}, "
            f"trials={model.n_trials}, seed={model.seed}")


def _perceived_heuristic(decoy_set: set[str], model: AttackerModel, trial: int) -> dict[str, float]:
    """The attacker's *belief* about each node's distance to the goal."""
    rng = random.Random(f"{model.seed}:{trial}:noise")
    perceived = {}
    for node in sorted(topo.NETWORK):
        eps = rng.gauss(0.0, model.noise) if model.noise > 0 else 0.0
        h = topo.HEURISTIC.get(node, math.inf)
        if h != math.inf:
            if model.noise > 0 and node != topo.REAL_ASSET:
                h = round(max(0.0, h + eps), 2)
            if model.lure > 0 and node in decoy_set:
                h = round(max(0.0, h - model.lure), 2)
        perceived[node] = h
    return perceived


def _detected_decoys(decoy_set: set[str], model: AttackerModel, trial: int) -> frozenset:
    """Decoys this attacker recognises as fake in this trial."""
    if model.detect_prob <= 0:
        return frozenset()
    rng = random.Random(f"{model.seed}:{trial}:detect")
    return frozenset(d for d in sorted(decoy_set) if rng.random() < model.detect_prob)


def reconstruct_path(parent: dict[str, str | None], end: str) -> list[str]:
    path = []
    current: str | None = end
    while current is not None:
        path.append(current)
        current = parent.get(current)
    return list(reversed(path))


def run_search(start: str, algorithm: str, decoys: Iterable[str],
               model: AttackerModel | None = None, trial: int = 0,
               record_events: bool = True) -> dict:
    """
    Simulate an attacker search (GBFS or A*) and optionally record every step.
    Replay must consume the event list; it must not rerun the algorithm.

    record_events=False skips building the (large) event log, which makes
    optimisation loops much faster.
    """
    if algorithm not in ("GBFS", "A*"):
        raise ValueError("algorithm must be 'GBFS' or 'A*'.")
    if start not in topo.NETWORK:
        raise ValueError(f"Unknown start node: {start!r}")
    decoy_set = set(decoys)
    if not decoy_set.issubset(topo.NETWORK):
        raise ValueError("Every placed decoy must exist in the network.")
    model = model or DEFAULT_MODEL
    h_of = _perceived_heuristic(decoy_set, model, trial)
    detected = _detected_decoys(decoy_set, model, trial)

    def priority(g: int, node: str):
        return h_of[node] if algorithm == "GBFS" else g + h_of[node]

    events: list[dict] = []

    if start in decoy_set and start not in detected:
        # A detected entry decoy falls through to the main loop, where the generic
        # "detected decoy" rule applies: it is avoided, nothing else is reachable,
        # and the run ends as "No route found".
        if record_events:
            events.append({
                "step": 1, "current_node": start, "evaluated_nodes": [],
                "selected_node": start, "g": 0, "h": h_of[start],
                "f": h_of[start], "frontier": [],
                "path_so_far": [start], "outcome": "Captured by decoy",
                "explanation": f"Entry point {start} is already a decoy, so capture occurs immediately."
            })
        return {"algorithm": algorithm, "start": start, "outcome": "Captured by decoy",
                "path": [start], "explored": 0, "cost": 0, "events": events, "avoided": []}

    if h_of[start] == math.inf:
        # The entry has no path to the asset (disconnected topology). Searching
        # its component would only waste work and could "capture" the attacker
        # on a decoy it would never be heading for, so report it explicitly.
        if record_events:
            events.append({
                "step": 1, "current_node": start, "evaluated_nodes": [
                    {"node": start, "g": 0, "h": math.inf, "f": math.inf,
                     "status": "unreachable (no path to asset)"}],
                "selected_node": start, "g": 0, "h": math.inf, "f": math.inf,
                "frontier": [], "path_so_far": [start], "outcome": "No route found",
                "explanation": f"{start} has no path to {topo.REAL_ASSET}; it is unreachable, so nothing is expanded."
            })
        return {"algorithm": algorithm, "start": start, "outcome": "No route found",
                "path": [], "explored": 0, "cost": 0, "events": events, "avoided": []}

    frontier: list = []
    counter = itertools.count()
    heapq.heappush(frontier, (priority(0, start), next(counter), start, 0))
    parent: dict[str, str | None] = {start: None}
    best_g = {start: 0}
    closed: set[str] = set()
    avoided: list[str] = []
    expanded = 0          # nodes whose neighbours were examined (terminal node excluded)
    step = 0

    def frontier_snapshot():
        # "f" is the heap key: f = h for GBFS and f = g + h for A* (same meaning as the "f" of an event).
        return [{"node": item[2], "g": item[3], "f": item[0]} for item in sorted(frontier)]

    while frontier:
        _, _, current, _stale_g = heapq.heappop(frontier)
        if current in closed:
            continue
        closed.add(current)
        step += 1
        # best_g is always consistent with parent[], even if this heap entry is stale.
        g_cost = best_g[current]
        h_cost = h_of[current]
        f_cost = priority(g_cost, current)

        if current in detected:
            avoided.append(current)
            if record_events:
                events.append({
                    "step": step, "current_node": current, "evaluated_nodes": [],
                    "selected_node": current, "g": g_cost, "h": h_cost, "f": f_cost,
                    "frontier": frontier_snapshot(),
                    "path_so_far": reconstruct_path(parent, current), "outcome": None,
                    "explanation": f"{current} is a decoy, but the attacker recognised it as fake and avoids it."
                })
            continue

        terminal = None
        if current in decoy_set:
            terminal = "Captured by decoy"
        elif current == topo.REAL_ASSET:
            terminal = "Real asset compromised"

        if terminal:
            path = reconstruct_path(parent, current)
            if record_events:
                events.append({
                    "step": step, "current_node": current, "evaluated_nodes": [],
                    "selected_node": current, "g": g_cost, "h": h_cost, "f": f_cost,
                    "frontier": frontier_snapshot(),
                    "path_so_far": path, "outcome": terminal,
                    "explanation": (
                        f"{current} is a decoy: the simulated attacker is captured."
                        if terminal == "Captured by decoy"
                        else f"The search reached {topo.REAL_ASSET}; the simulated outcome is compromise."
                    )
                })
            return {"algorithm": algorithm, "start": start, "outcome": terminal,
                    "path": path, "explored": expanded, "cost": g_cost,
                    "events": events, "avoided": avoided}

        expanded += 1
        evaluated = []
        for neighbor in sorted(topo.NETWORK[current]):
            h_n = h_of[neighbor]
            if h_n == math.inf:
                # Defensive: on a validated undirected graph a reachable node never has an
                # unreachable neighbour, but never push such a node onto the heap.
                if record_events:
                    evaluated.append({"node": neighbor, "g": None, "h": h_n, "f": h_n,
                                      "status": "unreachable (no path to asset)"})
                continue
            if neighbor in closed:
                if record_events:
                    g_known = best_g.get(neighbor)
                    evaluated.append({
                        "node": neighbor, "g": g_known, "h": h_n,
                        "f": h_n if algorithm == "GBFS" else (g_known if g_known is not None else math.inf) + h_n,
                        "status": "already explored"})
                continue
            new_g = g_cost + 1
            f_n = priority(new_g, neighbor)
            if new_g < best_g.get(neighbor, math.inf):
                best_g[neighbor] = new_g
                parent[neighbor] = current
                heapq.heappush(frontier, (f_n, next(counter), neighbor, new_g))
                status = "added to frontier"
            else:
                status = "not a better path"
            if record_events:
                evaluated.append({"node": neighbor, "g": new_g, "h": h_n, "f": f_n, "status": status})

        if record_events:
            events.append({
                "step": step, "current_node": current, "evaluated_nodes": evaluated,
                "selected_node": current, "g": g_cost, "h": h_cost, "f": f_cost,
                "frontier": frontier_snapshot(),
                "path_so_far": reconstruct_path(parent, current), "outcome": None,
                "explanation": (
                    f"Expanded {current}. " +
                    ("GBFS prioritizes h(n), the estimated distance to the goal."
                     if algorithm == "GBFS" else
                     "A* prioritizes g(n) + h(n), combining path cost and estimated remaining distance.")
                )
            })

    if record_events:
        events.append({
            "step": step + 1, "current_node": None, "evaluated_nodes": [],
            "selected_node": None, "g": None, "h": None, "f": None,
            "frontier": [], "path_so_far": [], "outcome": "No route found",
            "explanation": "The frontier is empty and no decoy or real asset was reached."
        })
    return {"algorithm": algorithm, "start": start, "outcome": "No route found",
            "path": [], "explored": expanded, "cost": 0, "events": events, "avoided": avoided}
