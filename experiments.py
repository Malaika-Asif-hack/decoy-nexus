"""Experiments: optimiser comparison and the text benchmark report."""

from __future__ import annotations

import math
import statistics
import time

import topology as topo
from attacker import DEFAULT_MODEL, AttackerModel, describe_model
from config import DECOY_BUDGET
from evaluation import cache_size, clear_cache, evaluate_placement
from optimizers import (check_budget, exhaustive_placement, hill_climb_placement,
                        random_baseline, simulated_annealing_placement)


# ---------------------------------------------------------------------------
# Experiments: optimiser comparison and larger random networks
# ---------------------------------------------------------------------------
def _timed(fn):
    t0 = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - t0


def _std(values) -> float:
    return statistics.pstdev(values) if len(values) > 1 else 0.0


def compare_optimizers(budget: int = DECOY_BUDGET, model: AttackerModel | None = None,
                       seeds: int = 10, restarts: int = 12, sa_iterations: int = 300,
                       random_trials: int = 100, exhaustive_limit: int = 3000,
                       random_seed: int = 17) -> list[dict]:
    """
    Run every optimiser under identical conditions and return one row each.
    Hill Climbing / Annealing are repeated over `seeds` seeds because a single
    seed says very little about a randomised algorithm. The evaluation cache is
    cleared before every run so "unique evals" and time are comparable.
    """
    check_budget(budget)
    model = model or DEFAULT_MODEL
    rows: list[dict] = []
    optimum = None

    if math.comb(len(topo.ELIGIBLE_DECOYS), budget) <= exhaustive_limit:
        clear_cache()
        (placement, ev, _), secs = _timed(lambda: exhaustive_placement(budget, model))
        optimum = ev["score"]
        rows.append({"method": "Exhaustive (exact)", "mean": ev["score"], "std": 0.0,
                     "best": ev["score"], "optimal_rate": 1.0, "evals": cache_size(),
                     "seconds": secs, "placement": placement})

    def run_many(label, runner):
        scores, evals, times, best_pl, best_sc = [], [], [], None, None
        for s in range(seeds):
            clear_cache()
            (pl, ev, _), secs = _timed(lambda: runner(s + 1))
            scores.append(ev["score"]); evals.append(cache_size()); times.append(secs)
            if best_sc is None or ev["score"] > best_sc:
                best_pl, best_sc = pl, ev["score"]
        rows.append({
            "method": label, "mean": statistics.fmean(scores), "std": _std(scores),
            "best": best_sc,
            "optimal_rate": (sum(sc >= optimum - 1e-9 for sc in scores) / len(scores)
                             if optimum is not None else None),
            "evals": statistics.fmean(evals), "seconds": statistics.fmean(times),
            "placement": best_pl})

    run_many(f"Hill Climbing ({restarts} restarts)",
             lambda s: hill_climb_placement(budget, restarts, s, model))
    run_many(f"Simulated Annealing ({sa_iterations} it.)",
             lambda s: simulated_annealing_placement(budget, sa_iterations, s, model=model))

    clear_cache()
    base, secs = _timed(lambda: random_baseline(random_trials, budget, random_seed, model))
    rows.append({"method": f"Random placement (x{random_trials})", "mean": base["mean_score"],
                 "std": _std(base["scores"]), "best": base["best"]["evaluation"]["score"],
                 "optimal_rate": (sum(sc >= optimum - 1e-9 for sc in base["scores"]) / len(base["scores"])
                                  if optimum is not None else None),
                 "evals": cache_size(), "seconds": secs, "placement": base["best"]["placement"]})
    return rows


def format_comparison(rows: list[dict]) -> str:
    head = f"{'Method':<30}{'Mean ± SD':>16}{'Best':>9}{'Reaches opt. score':>20}{'Unique evals':>14}{'Time(s)':>9}"
    lines = [head, "-" * len(head)]
    for r in rows:
        hit = "n/a" if r["optimal_rate"] is None else f"{100 * r['optimal_rate']:.0f}%"
        lines.append(f"{r['method']:<30}{r['mean']:>9.1f} ± {r['std']:<4.1f}{r['best']:>9.1f}"
                     f"{hit:>20}{r['evals']:>14.0f}{r['seconds']:>9.2f}")
    lines += ["",
              "Reaches opt. score = share of runs whose final SCORE >= the exhaustive optimum; "
              "tied placements all count, so it does not mean the same placement.",
              "Random row = score of ONE random placement (mean over draws); the other rows = "
              "the best placement each optimiser found."]
    return "\n".join(lines)


def format_algorithm_stats(label: str, evaluation: dict) -> str:
    lines = [f"{label}"]
    for name, s in evaluation["by_algorithm"].items():
        lines.append(f"  {name:<5} capture {s['capture_rate']:5.1f}%  compromise {s['compromise_rate']:5.1f}%  "
                     f"no-route {s['no_route_rate']:5.1f}%  avg nodes explored {s['mean_explored']:.2f}  "
                     f"avg path cost {s['mean_cost']:.2f}")
    return "\n".join(lines)


def benchmark_report(budget: int = DECOY_BUDGET, model: AttackerModel | None = None,
                     seeds: int = 10, restarts: int = 12, sa_iterations: int = 300,
                     random_seed: int = 17) -> str:
    """Full text report: optimiser comparison + GBFS vs A* behaviour."""
    model = model or DEFAULT_MODEL
    rows = compare_optimizers(budget, model, seeds, restarts, sa_iterations,
                              random_seed=random_seed)
    best_row = max(rows[:-1] or rows, key=lambda r: r["mean"])
    out = [
        f"Graph: {len(topo.NETWORK)} nodes, {len(topo.ELIGIBLE_DECOYS)} eligible decoy sites, "
        f"entries={', '.join(topo.ENTRY_NODES)}, asset={topo.REAL_ASSET}",
        f"Decoy budget: {budget}   Attacker: {describe_model(model)}",
        f"Search space: {math.comb(len(topo.ELIGIBLE_DECOYS), budget)} placements",
        *(["NOTE: only one possible placement exists at this budget, so every optimiser "
           "trivially returns it and the comparison below is not informative."]
          if budget in (0, len(topo.ELIGIBLE_DECOYS)) else []),
        "", format_comparison(rows), "",
        f"Best placement found: {', '.join(best_row['placement']) or '(none)'}", "",
        format_algorithm_stats("GBFS vs A* with NO decoys (shows path quality):",
                               evaluate_placement((), model=model)),
        "",
        format_algorithm_stats("GBFS vs A* with the best placement:",
                               evaluate_placement(best_row["placement"], model=model)),
    ]
    return "\n".join(out)
