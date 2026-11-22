"""Scoring of a decoy placement (memoised, supports Monte Carlo attackers)."""

from __future__ import annotations

from typing import Iterable

import topology as topo
from attacker import DEFAULT_MODEL, AttackerModel, run_search
from config import W_CAPTURE, W_COMPROMISE, W_DECOY_COST, W_NO_ROUTE

_EVAL_CACHE: dict = {}
_EVAL_CACHE_LIMIT = 50_000


def clear_cache() -> None:
    _EVAL_CACHE.clear()


def cache_size() -> int:
    return len(_EVAL_CACHE)


# Belt and braces: the key contains topo.VERSION AND the cache is emptied on change.
topo.add_change_listener(clear_cache)


def _summarise_by_algorithm(results: list[dict]) -> dict[str, dict]:
    summary: dict[str, dict] = {}
    for algorithm in dict.fromkeys(r["algorithm"] for r in results):
        runs = [r for r in results if r["algorithm"] == algorithm]
        with_path = [r for r in runs if r["path"]]
        n = len(runs)
        summary[algorithm] = {
            "runs": n,
            "capture_rate": 100 * sum(r["outcome"] == "Captured by decoy" for r in runs) / n,
            "compromise_rate": 100 * sum(r["outcome"] == "Real asset compromised" for r in runs) / n,
            "no_route_rate": 100 * sum(r["outcome"] == "No route found" for r in runs) / n,
            "mean_explored": sum(r["explored"] for r in runs) / n,
            "mean_cost": (sum(r["cost"] for r in with_path) / len(with_path)) if with_path else 0.0,
        }
    return summary


def evaluate_placement(decoys: Iterable[str], algorithms=("GBFS", "A*"),
                       model: AttackerModel | None = None) -> dict:
    """
    Evaluate a placement across every entry point and algorithm.
    For a stochastic attacker the evaluation is repeated model.trials times
    (Monte Carlo) and the score is the average per-trial score.
    Results are memoised, so repeated hill-climbing visits cost nothing.
    """
    decoys = tuple(sorted(set(decoys)))
    if not set(decoys).issubset(topo.ELIGIBLE_DECOYS):
        raise ValueError("Placement contains nodes that are not eligible decoy locations.")
    model = model or DEFAULT_MODEL
    # The topology version is part of the key, so an entry computed on an older
    # graph can never be returned even if some code path forgets to clear the cache.
    key = (topo.VERSION, decoys, tuple(algorithms), model)
    cached = _EVAL_CACHE.get(key)
    if cached is not None:
        return cached

    results = [
        run_search(start, algorithm, decoys, model=model, trial=trial, record_events=False)
        for trial in range(model.n_trials)
        for algorithm in algorithms
        for start in topo.ENTRY_NODES
    ]
    captures = sum(r["outcome"] == "Captured by decoy" for r in results)
    compromises = sum(r["outcome"] == "Real asset compromised" for r in results)
    no_routes = len(results) - captures - compromises

    raw = captures * W_CAPTURE + compromises * W_COMPROMISE + no_routes * W_NO_ROUTE
    score = raw if model.n_trials == 1 else round(raw / model.n_trials, 2)
    score += len(decoys) * W_DECOY_COST

    evaluation = {
        "score": score,
        "captures": captures,
        "compromises": compromises,
        "no_routes": no_routes,
        "total": len(results),
        "capture_rate": 100 * captures / len(results) if results else 0,
        "compromise_rate": 100 * compromises / len(results) if results else 0,
        "by_algorithm": _summarise_by_algorithm(results),
        "results": results,
    }
    if len(_EVAL_CACHE) >= _EVAL_CACHE_LIMIT:
        _EVAL_CACHE.clear()
    _EVAL_CACHE[key] = evaluation
    return evaluation
