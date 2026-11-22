"""
Unit tests (30). Run with any of:
    python main.py --selftest
    python test_decoy_nexus.py        (no dependencies)
    pytest                            (if installed)
No display is needed: the builder's logic is tested through TopologyDraft.
"""

from __future__ import annotations

import itertools

import topology as topo
from attacker import AttackerModel, run_search
from evaluation import cache_size, clear_cache, evaluate_placement
from experiments import benchmark_report, compare_optimizers, format_comparison
from optimizers import exhaustive_placement, hill_climb_placement, simulated_annealing_placement
from topology import (apply_topology, generate_random_topology, snapshot_topology,
                      validate_topology)
from topology_draft import TopologyDraft


# ---------------------------------------------------------------------------
# Self tests (python Decoy_Nexus_improved.py --selftest)
# ---------------------------------------------------------------------------
def test_default_topology_is_valid():
    validate_topology(topo.NETWORK, topo.POSITIONS, topo.ENTRY_NODES, topo.REAL_ASSET, topo.ELIGIBLE_DECOYS)


def test_no_decoys_means_full_compromise():
    ev = evaluate_placement(())
    assert ev["compromises"] == ev["total"] and ev["captures"] == 0


def test_blocking_every_asset_neighbour_captures_everything():
    cut = [n for n in topo.NETWORK[topo.REAL_ASSET] if n in topo.ELIGIBLE_DECOYS]
    ev = evaluate_placement(cut)
    assert ev["capture_rate"] == 100 and ev["compromises"] == 0


def test_astar_never_costs_more_than_gbfs_with_exact_heuristic():
    for start in topo.ENTRY_NODES:
        g = run_search(start, "GBFS", (), record_events=False)
        a = run_search(start, "A*", (), record_events=False)
        assert a["cost"] <= g["cost"]


def test_events_are_skipped_but_results_match():
    full = run_search("Internet", "A*", ["Database"])
    lean = run_search("Internet", "A*", ["Database"], record_events=False)
    assert full["events"] and not lean["events"]
    assert {k: full[k] for k in ("outcome", "path", "explored", "cost")} == \
           {k: lean[k] for k in ("outcome", "path", "explored", "cost")}


def test_hill_climbing_matches_exhaustive_on_default_graph():
    _, best, _ = exhaustive_placement(2)
    _, hc, _ = hill_climb_placement(2, restarts=12, seed=7)
    assert hc["score"] == best["score"]


def test_annealing_returns_valid_placement():
    placement, ev, _ = simulated_annealing_placement(2, iterations=100, seed=3)
    assert len(placement) == 2 and set(placement) <= set(topo.ELIGIBLE_DECOYS)


def test_runs_are_reproducible_for_a_given_seed():
    model = AttackerModel(noise=1.0, detect_prob=0.3, trials=10, seed=5)
    a = evaluate_placement(["Database", "FileServer"], model=model)["score"]
    clear_cache()
    b = evaluate_placement(["Database", "FileServer"], model=model)["score"]
    assert a == b


def test_perfect_detection_defeats_decoys():
    cut = [n for n in topo.NETWORK[topo.REAL_ASSET] if n in topo.ELIGIBLE_DECOYS]
    ev = evaluate_placement(cut, model=AttackerModel(detect_prob=1.0, trials=3))
    assert ev["captures"] == 0


def test_noise_changes_gbfs_but_run_still_terminates():
    model = AttackerModel(noise=2.0, trials=20, seed=1)
    ev = evaluate_placement(["Database"], model=model)
    assert ev["total"] == 6 * 20


def test_random_topologies_are_valid_and_connected():
    for seed in range(15):
        network, pos, entries, goal, elig = generate_random_topology(12, seed)
        validate_topology(network, pos, entries, goal, elig)
        seen, stack = {"Internet"}, ["Internet"]
        while stack:
            for nb in network[stack.pop()]:
                if nb not in seen:
                    seen.add(nb); stack.append(nb)
        assert seen == set(network)


def test_cache_is_invalidated_when_topology_changes():
    saved = snapshot_topology()
    try:
        evaluate_placement(())
        assert cache_size() > 0
        apply_topology(*generate_random_topology(10, 2))
        assert cache_size() == 0
    finally:
        apply_topology(*saved)


# ---- regression tests for the portfolio fixes ------------------------------
def _cut_placement():
    """Decoys on every neighbour of the real asset: with a perfect attacker this captures everything."""
    return [n for n in topo.NETWORK[topo.REAL_ASSET] if n in topo.ELIGIBLE_DECOYS]


def test_cache_key_includes_topology_version():          # BUG 1
    clear_cache()
    evaluate_placement(())
    before = cache_size()
    original = topo.VERSION
    try:
        topo.VERSION = original + 1   # a topology change that "forgot" to clear the cache
        evaluate_placement(())
        assert cache_size() == before + 1, "stale cache entry was reused across topology versions"
    finally:
        topo.VERSION = original
        clear_cache()

def _island_topology():
    network = {"Internet": ["GatewayA"], "GatewayA": ["Internet", "Host1"],
               "Host1": ["GatewayA", "RealAsset"], "RealAsset": ["Host1"],
               "IslandEntry": ["IslandHost"], "IslandHost": ["IslandEntry"]}
    positions = {n: (0.1 + 0.15 * i, 0.5) for i, n in enumerate(network)}
    return (network, positions, ["Internet", "IslandEntry"], "RealAsset",
            ["GatewayA", "Host1", "IslandHost"])


def test_unreachable_entry_is_reported_not_expanded():    # BUG 2
    saved = snapshot_topology()
    try:
        apply_topology(*_island_topology())
        # A decoy on the island used to "capture" an attacker who could never reach the asset.
        result = run_search("IslandEntry", "GBFS", ["IslandHost"])
        assert result["outcome"] == "No route found" and result["explored"] == 0
        assert any("unreachable" in str(item.get("status", ""))
                   for event in result["events"] for item in event["evaluated_nodes"])
        # The connected entry is unaffected.
        assert run_search("Internet", "A*", [])["outcome"] == "Real asset compromised"
    finally:
        apply_topology(*saved)


def test_entry_decoy_respects_detection():                 # BUG 3
    undetected = run_search("Internet", "GBFS", ["Internet"], model=AttackerModel(detect_prob=0.0))
    assert undetected["outcome"] == "Captured by decoy"
    detected = run_search("Internet", "GBFS", ["Internet"], model=AttackerModel(detect_prob=1.0, trials=1))
    assert detected["outcome"] == "No route found" and "Internet" in detected["avoided"]


def test_annealing_reports_degenerate_budgets():           # BUG 4
    for budget in (0, len(topo.ELIGIBLE_DECOYS)):
        notes: list[str] = []
        placement, _, evaluations = simulated_annealing_placement(budget, iterations=50, seed=1, notes=notes)
        assert len(placement) == budget and evaluations == 1
        assert notes and "exactly one possible placement" in notes[0]
    notes = []
    simulated_annealing_placement(2, iterations=20, seed=1, notes=notes)
    assert notes == []
    assert "only one possible placement" in benchmark_report(budget=0, seeds=1, restarts=1, sa_iterations=5)


def test_invalid_models_are_rejected_at_construction():    # BUG 5 / BUG 9
    bad = [dict(noise=-1.0), dict(noise=float("nan")), dict(noise=float("inf")),
           dict(detect_prob=1.5), dict(detect_prob=-0.1), dict(detect_prob=float("nan")),
           dict(lure=-0.5), dict(trials=0)]
    for kwargs in bad:
        try:
            AttackerModel(**kwargs)
        except ValueError:
            continue
        raise AssertionError(f"AttackerModel({kwargs}) should have raised ValueError")
    AttackerModel(noise=0.0, detect_prob=1.0, lure=0.0, trials=1)   # boundary values are fine


def test_baseline_seed_is_configurable():                  # BUG 6
    a = compare_optimizers(2, seeds=1, restarts=1, sa_iterations=5, random_trials=40, random_seed=1)[-1]
    b = compare_optimizers(2, seeds=1, restarts=1, sa_iterations=5, random_trials=40, random_seed=2)[-1]
    a2 = compare_optimizers(2, seeds=1, restarts=1, sa_iterations=5, random_trials=40, random_seed=1)[-1]
    assert a["mean"] == a2["mean"]          # same seed -> reproducible
    assert a["mean"] != b["mean"]           # different seed -> different draws


def test_zero_detection_matches_default_model():           # BUG 7
    placement = ["Database", "FileServer"]
    plain = evaluate_placement(placement)
    zero = evaluate_placement(placement, model=AttackerModel(detect_prob=0.0, trials=25))
    assert (plain["captures"], plain["compromises"], plain["score"]) == \
           (zero["captures"], zero["compromises"], zero["score"])


def test_partial_detection_gives_mixed_outcomes():         # BUG 7
    ev = evaluate_placement(_cut_placement(), model=AttackerModel(detect_prob=0.5, trials=60, seed=3))
    assert 0 < ev["captures"] < ev["total"], "p=0.5 must produce both captures and misses"
    assert ev["no_routes"] > 0                      # both decoys spotted -> nothing reachable
    assert ev["compromises"] == 0                   # a spotted decoy is avoided, never a way past the cut


def test_capture_rate_falls_as_detection_rises():          # BUG 7
    rates = [evaluate_placement(_cut_placement(),
                                model=AttackerModel(detect_prob=p, trials=80, seed=11))["capture_rate"]
             for p in (0.0, 0.3, 0.6, 0.9, 1.0)]
    assert rates == sorted(rates, reverse=True), rates
    assert rates[0] == 100 and rates[-1] == 0


def test_frontier_f_matches_each_algorithm():              # BUG 8
    for algorithm in ("GBFS", "A*"):
        checked = 0
        for event in run_search("Internet", algorithm, [])["events"]:
            for item in event["frontier"]:
                assert "priority" not in item
                expected = topo.HEURISTIC[item["node"]] + (0 if algorithm == "GBFS" else item["g"])
                assert item["f"] == expected, (algorithm, item)
                checked += 1
        assert checked > 0


def test_comparison_table_explains_ties():                 # BUG 10
    table = format_comparison(compare_optimizers(2, seeds=1, restarts=1, sa_iterations=5, random_trials=5))
    assert "Reaches opt. score" in table and "Hits opt." not in table
    assert "tied placements all count" in table


def test_exhaustive_breaks_ties_by_eligible_list_order():  # documents the README tie-breaking rule
    scored = {pl: evaluate_placement(pl)["score"] for pl in itertools.combinations(topo.ELIGIBLE_DECOYS, 2)}
    best = max(scored.values())
    tied = [pl for pl, sc in scored.items() if sc == best]
    assert len(tied) > 1, "this test needs a genuine tie to be meaningful"
    assert exhaustive_placement(2)[0] == tied[0]       # first in itertools.combinations order


# ---- TopologyDraft (the logic behind the visual builder) ---------------------
def _small_draft():
    draft = TopologyDraft()
    for name, x in (("Net", 0.1), ("Gate", 0.35), ("Host", 0.6), ("Crown", 0.9)):
        draft.add_node(name, x, 0.5)
    draft.toggle_edge("Net", "Gate"); draft.toggle_edge("Gate", "Host"); draft.toggle_edge("Host", "Crown")
    draft.toggle_entry("Net"); draft.set_asset("Crown")
    return draft


def test_draft_builds_a_topology_the_simulator_accepts():
    saved = snapshot_topology()
    try:
        network, positions, entries, asset, eligible = _small_draft().to_topology()
        apply_topology(network, positions, entries, asset, eligible)
        assert eligible == ["Gate", "Host"] and asset == "Crown" and entries == ["Net"]
        assert run_search("Net", "A*", [])["path"] == ["Net", "Gate", "Host", "Crown"]
        assert run_search("Net", "A*", ["Host"])["outcome"] == "Captured by decoy"
    finally:
        apply_topology(*saved)


def test_draft_edges_are_symmetric_and_toggle():
    draft = _small_draft()
    network = draft.to_topology()[0]
    assert all(a in network[b] for a, nbs in network.items() for b in nbs)
    assert draft.toggle_edge("Net", "Host") is True and draft.toggle_edge("Net", "Host") is False


def test_draft_remove_node_cleans_up_everything():
    draft = _small_draft()
    draft.remove_node("Gate")
    assert "Gate" not in draft.positions and all("Gate" not in e for e in draft.edges)
    draft.remove_node("Crown")
    assert draft.asset is None
    draft.remove_node("Net")
    assert draft.entries == []


def test_draft_rejects_bad_input():
    draft = _small_draft()
    for action in (lambda: draft.add_node("Net", 0.5, 0.5), lambda: draft.add_node("  ", 0.5, 0.5),
                   lambda: draft.add_node("Far", 1.5, 0.5), lambda: draft.toggle_edge("Net", "Net"),
                   lambda: draft.toggle_edge("Net", "Ghost"), lambda: draft.toggle_entry("Crown")):
        try:
            action()
        except ValueError:
            continue
        raise AssertionError("expected ValueError")
    empty = TopologyDraft()
    try:
        empty.to_topology()
    except ValueError:
        pass
    else:
        raise AssertionError("an empty draft must not produce a topology")


def test_draft_warns_about_unreachable_entries():
    draft = _small_draft()
    assert draft.warnings() == []
    draft.add_node("Orphan", 0.5, 0.9)
    draft.toggle_entry("Orphan")
    assert any("Orphan" in w and "no path" in w for w in draft.warnings())


def test_draft_from_active_round_trips_the_default_network():
    network, positions, entries, asset, eligible = TopologyDraft.from_active().to_topology()
    assert {n: sorted(v) for n, v in topo.NETWORK.items()} == network
    assert entries == topo.ENTRY_NODES and asset == topo.REAL_ASSET
    assert sorted(eligible) == sorted(topo.ELIGIBLE_DECOYS)



def test_topology_rejects_non_string_neighbor_names():
    network = {"Entry": [["Asset"]], "Asset": ["Entry"]}
    try:
        validate_topology(network, {"Entry": (0.2, 0.2), "Asset": (0.8, 0.8)},
                          ["Entry"], "Asset", [])
    except ValueError as exc:
        assert "string node names" in str(exc)
    else:
        raise AssertionError("non-string neighbor names must be rejected cleanly")


def test_topology_rejects_non_finite_positions():
    network = {"Entry": ["Host"], "Host": ["Entry", "Asset"], "Asset": ["Host"]}
    positions = {"Entry": (0.1, 0.1), "Host": (float("nan"), 0.5), "Asset": (0.9, 0.9)}
    try:
        validate_topology(network, positions, ["Entry"], "Asset", ["Host"])
    except ValueError as exc:
        assert "finite normalized" in str(exc)
    else:
        raise AssertionError("NaN coordinates must be rejected")


def test_topology_rejects_invalid_entry_metadata():
    try:
        validate_topology(topo.NETWORK, topo.POSITIONS, "Internet", topo.REAL_ASSET,
                          topo.ELIGIBLE_DECOYS)
    except ValueError as exc:
        assert "entry point" in str(exc)
    else:
        raise AssertionError("entry_nodes must be a list")

def run_self_tests() -> bool:
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failures = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as exc:  # noqa: BLE001 - report every failure
            failures += 1
            print(f"FAIL  {name}: {exc!r}")
    print(f"\n{len(tests) - failures}/{len(tests)} tests passed")
    return failures == 0




if __name__ == "__main__":
    raise SystemExit(0 if run_self_tests() else 1)
