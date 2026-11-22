"""Defender side: Hill Climbing, Simulated Annealing, and the exhaustive / random baselines."""

from __future__ import annotations

import itertools
import math
import random
from typing import Iterable

import topology as topo
from attacker import AttackerModel
from config import DECOY_BUDGET
from evaluation import evaluate_placement


# ---------------------------------------------------------------------------
# Defender optimisers
# ---------------------------------------------------------------------------
def check_budget(budget) -> None:
    if not isinstance(budget, int) or budget < 0 or budget > len(topo.ELIGIBLE_DECOYS):
        raise ValueError(f"Decoy budget must be between 0 and {len(topo.ELIGIBLE_DECOYS)}.")


def placement_neighbors(placement: Iterable[str]) -> list[tuple[str, ...]]:
    """Generate placements by swapping one selected decoy with one unselected node."""
    current = set(placement)
    neighbors = set()
    for removed in current:
        for added in set(topo.ELIGIBLE_DECOYS) - current:
            candidate = (current - {removed}) | {added}
            neighbors.add(tuple(sorted(candidate)))
    return sorted(neighbors)


def hill_climb_placement(
    budget: int = DECOY_BUDGET, restarts: int = 12, seed: int = 7,
    model: AttackerModel | None = None, trace: list | None = None,
) -> tuple[tuple[str, ...], dict, int]:
    """
    Steepest-ascent Hill Climbing with random restarts.
    Each move swaps one decoy location. A restart stops at a local optimum.
    If `trace` is a list, the best score so far is appended after every restart
    (useful for plotting convergence).
    """
    check_budget(budget)
    if not isinstance(restarts, int) or restarts < 1:
        raise ValueError("Restart count must be a positive integer.")
    rng = random.Random(seed)
    best_placement = None
    best_eval = None
    evaluations = 0

    for _ in range(restarts):
        current = tuple(sorted(rng.sample(topo.ELIGIBLE_DECOYS, budget)))
        current_eval = evaluate_placement(current, model=model)
        evaluations += 1

        while True:
            candidates = []
            for neighbor in placement_neighbors(current):
                if len(neighbor) != budget:
                    continue
                result = evaluate_placement(neighbor, model=model)
                evaluations += 1
                candidates.append((result["score"], neighbor, result))
            if not candidates:
                break
            # Deterministic tie-break keeps runs reproducible.
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            best_neighbor_score, best_neighbor, best_neighbor_eval = candidates[0]
            if best_neighbor_score <= current_eval["score"]:
                break
            current, current_eval = best_neighbor, best_neighbor_eval

        if best_eval is None or current_eval["score"] > best_eval["score"]:
            best_placement, best_eval = current, current_eval
        if trace is not None:
            trace.append(best_eval["score"])

    assert best_placement is not None and best_eval is not None
    return best_placement, best_eval, evaluations


def simulated_annealing_placement(
    budget: int = DECOY_BUDGET, iterations: int = 300, seed: int = 7,
    start_temp: float = 60.0, cooling: float = 0.985,
    model: AttackerModel | None = None, notes: list[str] | None = None,
) -> tuple[tuple[str, ...], dict, int]:
    """
    Simulated Annealing over the same swap neighbourhood. Unlike Hill Climbing it
    sometimes accepts a worse placement (probability exp(delta / T)), which lets
    it escape local optima without restarts. T cools geometrically.

    If the budget is 0 or equals the number of eligible nodes there is exactly one
    possible placement, so there is nothing to anneal: it is returned unchanged and
    an explanation is appended to `notes` (when a list is supplied).
    """
    check_budget(budget)
    if not isinstance(iterations, int) or iterations < 1:
        raise ValueError("Iterations must be a positive integer.")
    rng = random.Random(seed)
    current = tuple(sorted(rng.sample(topo.ELIGIBLE_DECOYS, budget)))
    current_eval = evaluate_placement(current, model=model)
    best_placement, best_eval = current, current_eval
    evaluations = 1
    temperature = start_temp
    if budget in (0, len(topo.ELIGIBLE_DECOYS)):
        if notes is not None:
            notes.append(f"Simulated Annealing did nothing: budget {budget} with "
                         f"{len(topo.ELIGIBLE_DECOYS)} eligible nodes leaves exactly one possible placement.")
        return best_placement, best_eval, evaluations
    for _ in range(iterations):
        options = [n for n in placement_neighbors(current) if len(n) == budget]
        if not options:
            break
        candidate = rng.choice(options)
        candidate_eval = evaluate_placement(candidate, model=model)
        evaluations += 1
        delta = candidate_eval["score"] - current_eval["score"]
        if delta >= 0 or rng.random() < math.exp(delta / max(temperature, 1e-9)):
            current, current_eval = candidate, candidate_eval
        if current_eval["score"] > best_eval["score"]:
            best_placement, best_eval = current, current_eval
        temperature *= cooling
    return best_placement, best_eval, evaluations


def exhaustive_placement(budget: int = DECOY_BUDGET,
                         model: AttackerModel | None = None) -> tuple[tuple[str, ...], dict, int]:
    """Exact baseline: inspect every allowed combination."""
    check_budget(budget)
    best_placement = None
    best_eval = None
    evaluations = 0
    for placement in itertools.combinations(topo.ELIGIBLE_DECOYS, budget):
        result = evaluate_placement(placement, model=model)
        evaluations += 1
        if best_eval is None or result["score"] > best_eval["score"]:
            best_placement, best_eval = tuple(placement), result
    assert best_placement is not None and best_eval is not None
    return best_placement, best_eval, evaluations


def random_baseline(trials: int = 100, budget: int = DECOY_BUDGET, seed: int = 17,
                    model: AttackerModel | None = None) -> dict:
    """Estimate random-placement performance over reproducible trials."""
    check_budget(budget)
    if not isinstance(trials, int) or trials < 1:
        raise ValueError("Random baseline trials must be a positive integer.")
    rng = random.Random(seed)
    scores = []
    best = None
    for _ in range(trials):
        placement = tuple(sorted(rng.sample(topo.ELIGIBLE_DECOYS, budget)))
        result = evaluate_placement(placement, model=model)
        scores.append(result["score"])
        if best is None or result["score"] > best["evaluation"]["score"]:
            best = {"placement": placement, "evaluation": result}
    return {"mean_score": sum(scores) / len(scores), "scores": scores,
            "best": best, "trials": len(scores)}
