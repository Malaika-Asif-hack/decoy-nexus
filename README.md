# Decoy Nexus

> **AI honeypot placement simulator** — graph search, defensive optimisation, comparative experiments and an interactive local dashboard.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Interface](https://img.shields.io/badge/Interface-Web%20dashboard-6744C0)
![Tests](https://img.shields.io/badge/Verified%20self--tests-33%2F33-248A3D)

## Dashboard preview

Captured from the actual running dashboard against the default synthetic 11-node network. The project includes an interactive topology map, step-by-step graph search, placement optimisation and comparative benchmarks.

![Decoy Nexus dashboard with optimised honeypot placement](screenshots/01-dashboard.jpg)

| Graph search replay | Optimiser benchmark |
| --- | --- |
| [![Step-by-step graph search replay](screenshots/02-search-replay.jpg)](screenshots/02-search-replay.jpg) | [![Comparative benchmark results](screenshots/03-benchmark.jpg)](screenshots/03-benchmark.jpg) |

Run `python main.py` to explore these views interactively. The [dashboard capture workflow](.github/workflows/dashboard-preview.yml) verifies the simulation and generates reproducible screenshots from the live local application.

## At a glance

| Explore | Method |
| --- | --- |
| Simulated attacker paths | Greedy Best-First Search and A* |
| Defender decoy placement | Hill climbing, simulated annealing and exhaustive comparison |
| Evaluation | Seeded topology, capture/compromise outcomes and Monte Carlo trials |
| Interface | Local browser dashboard, graph topology editor and benchmark CLI |

**Verification:** 33/33 self-tests passed, the default benchmark completed, and both the dashboard and its state API returned successful local HTTP responses. All simulated paths use an in-memory graph; no real network is scanned.

> The placement simulation runs on an in-memory graph. Its optional web dashboard starts a local HTTP server on the loopback interface. Simulated attacker paths are graph traversals.

## What this is — and what it is not

**It is** a small, self-contained study of one question: *given a limited number
of decoys, where on a network should a defender put them so that an attacker
who is heading for the real asset is most likely to hit a decoy first?*

- The **attacker** is a graph search (Greedy Best-First Search or A\*) that walks
  from an entry point toward the real asset.
- The **defender** is an optimiser (Hill Climbing with restarts, or Simulated
  Annealing) that chooses decoy locations, judged against an exact exhaustive
  search.
- The **attacker can be made imperfect** (noisy distance estimates, decoy
  detection, lure) and is then evaluated by Monte Carlo trials.

**It is not** a model of real attackers, a calibrated risk model, or a
production tool. The graph is tiny, the capture rule is deliberately simple
("touch a decoy → captured"), and the scoring weights are judgement calls (see
[Objective function](#objective-function)). Read [Known limitations](#known-limitations)
before drawing conclusions from any number below.

---

## Run it

Uses only the standard library. Developed and tested on Python 3.12; it should
work on 3.9+ but I have not verified that.

```bash
python main.py                  # web dashboard (opens your browser)
python main.py --selftest       # 33 built-in tests, no display needed
python main.py --benchmark      # optimiser + algorithm comparison (CLI)
```

### Benchmark flags

| Flag | Default | Meaning |
|---|---|---|
| `--budget N` | 2 | decoys the defender may place |
| `--noise X` | 0 | std-dev of the attacker's distance-estimate error |
| `--detect P` | 0 | probability the attacker recognises a decoy and avoids it |
| `--lure X` | 0 | how much *closer* to the goal a decoy looks |
| `--trials N` | 30 | Monte Carlo trials per evaluation (only used if noise/detect > 0) |
| `--seed N` | 0 | seed of the attacker model |
| `--seeds N` | 10 | how many seeds each randomised optimiser gets |
| `--baseline-seed N` | 17 | seed of the random-placement baseline (see [methodology](#benchmark-methodology)) |
| `--random N` | – | benchmark on a random N-node network instead of the default one |
| `--topo-seed N` | 1 | seed of that random network |

```bash
python main.py --benchmark --noise 1.0 --detect 0.3 --lure 1.0 --trials 40
python main.py --benchmark --random 24 --topo-seed 5 --budget 3 --noise 2 --detect 0.6 --lure 1
```

Real output (default 11-node network, realistic attacker):

```
Method                               Mean ± SD     Best  Reaches opt. score  Unique evals  Time(s)
Exhaustive (exact)                557.0 ± 0.0     557.0                100%            21     0.23
Hill Climbing (12 restarts)       557.0 ± 0.0     557.0                100%            21     0.21
Simulated Annealing (300 it.)     557.0 ± 0.0     557.0                100%            16     0.18
Random placement (x100)            94.4 ± 194.6    557.0                  6%            21     0.22
```

### Dashboard

Choose an entry point, algorithm and decoys (click eligible nodes), then
**Run Attack**, **Compare with Exact Baseline**, or the optimiser buttons.
Replay controls step through every expansion the search made. The
**ATTACKER REALISM** row sets noise / detect / lure / trials; **Benchmark
Optimizers** runs the comparison above on the current network.

**Topology Builder** (visual editor) — build or modify a network with the mouse:

| Action | How |
|---|---|
| add a node | *Add node* mode → click empty canvas space → type a name |
| select a node | click it (in *Add node* mode) |
| connect / disconnect two nodes | *Connect nodes* mode → click one node, then another |
| mark entry point / real asset | select a node → *Toggle entry point* / *Set as real asset* |
| remove a node | right-click it, press `Delete`, or *Remove selected* |
| apply | *Validate & Apply* (runs the same validation as JSON import; warns if an entry cannot reach the asset) |

JSON import/edit/export and CSV edge-list import are still available.

---

## Architecture

Twelve small modules in one folder. Each imports only from the ones above it, so
there are no cycles:

| File | Responsibility |
|---|---|
| `config.py` | default decoy budget and the scoring weights |
| `theme.py` | colours for the dashboard |
| `topology.py` | the active graph, validation, `apply_topology`, BFS distances (the heuristic), `generate_random_topology`, change `VERSION` |
| `attacker.py` | `AttackerModel` (frozen, self-validating dataclass) and `run_search` (GBFS / A\*) |
| `evaluation.py` | `evaluate_placement` — scores a placement over all entries × algorithms × trials, memoised |
| `optimizers.py` | Hill Climbing, Simulated Annealing, exhaustive and random baselines |
| `experiments.py` | `compare_optimizers`, `benchmark_report` |
| `topology_draft.py` | `TopologyDraft`: topology editing rules |
| `main.py` | command-line entry point (dashboard / `--selftest` / `--benchmark`) |
| `test_decoy_nexus.py` | the 30 unit tests |

```
config, theme
    ↑
topology ◄──────────────┐  (change listener + VERSION in the cache key)
    ↑                    │
attacker                 │
    ↑                    │
evaluation ──────────────┘
    ↑
optimizers ──► experiments ──► gui, main
topology_draft ──► dashboard_server ──► dashboard/index.html
```

Design points worth knowing:

- **The topology is global, swappable state, so modules read it through the module.**
  The dashboard can import, edit or build a network at runtime, and `apply_topology`
  rebinds the names. Code therefore writes `topo.NETWORK` and `topo.REAL_ASSET`,
  and must **not** write `from topology import NETWORK`, which would keep pointing
  at the old graph. `topology.VERSION` is bumped on every change; it is part of
  every cache key, and `evaluation.py` also registers a listener that empties the
  cache.
- **The attacker's search is the single source of truth.** `run_search` records
  every step as an event; the dashboard replay *consumes* those events and never
  re-runs the algorithm, so what you see is exactly what was computed.
  Optimisation loops call it with `record_events=False` to skip the logging.
- **The dashboard is browser-based.** `main.py` starts the local standard-library
  HTTP server, so `--selftest` and `--benchmark` work without opening a browser.

### Search details

`f(n)` is the priority the frontier is ordered by: **GBFS uses `f = h(n)`;
A\* uses `f = g(n) + h(n)`.** Replay events and frontier entries both call it
`f`. `h(n)` is the attacker's *perceived* distance to the real asset: the exact
BFS distance, plus Gaussian noise if `noise > 0`, minus `lure` for decoys.
Unreachable nodes have `h = ∞` and are never expanded
(see [unreachable nodes](#unreachable-nodes)).

---

## Objective function

Each (entry point × algorithm × trial) run ends in one of three outcomes. A
placement's score is the per-trial sum, averaged over trials, minus a decoy cost:

| Outcome | Weight | Reasoning |
|---|---|---|
| Captured by decoy | **+100** | the defender's goal |
| Real asset compromised | **−150** | failure of the defence's whole purpose; penalised 1.5× the reward |
| No route found | **−10** | neither caught nor breached; mildly bad (it hides the asset only by luck of the search) |
| per decoy placed | **−5** | small cost; constant for a fixed budget, so it only matters if the budget varies |

These are **named constants** (`W_CAPTURE`, `W_COMPROMISE`, `W_NO_ROUTE`,
`W_DECOY_COST`) so a sensitivity analysis is a one-line change. They are judgement
calls, not calibrated to any real cost. One consequence worth knowing: a coin-flip
between capture and compromise is worth `(100 − 150) / 2 = −25` per run, which is
*worse* than a certain "no route" (−10), so the optimiser will prefer a placement
that reliably blocks over one that gambles.

## Tie-breaking

Everything is deterministic given its seeds, but ties are broken in **four
different places by four different rules**, so do not expect two optimisers to
return the same placement when scores tie:

1. **Expansion order** — a node's neighbours are visited in sorted node-name order.
2. **Frontier ties** — equal priorities pop in insertion order (FIFO counter).
3. **Exhaustive search** — iterates `itertools.combinations` over `ELIGIBLE_DECOYS`
   (list order) and keeps the *first* strictly better one, so among ties it
   returns the first in list order.
4. **Hill Climbing** — sorts neighbours by `(score, placement tuple)` descending, so
   among equal-scoring neighbours it prefers the lexicographically *largest*, and
   only moves on a strict improvement.

On the default network four placements tie at the optimum score of 590;
exhaustive search returns `('WebServer', 'Application')`, hill climbing returns
`('CustomerRecords', 'WebServer')`. Both are optimal. This is why the benchmark
column compares **scores**, not placements (next section). Test:
`test_exhaustive_breaks_ties_by_eligible_list_order`.

## Attacker model

| Parameter | Effect | Why it exists |
|---|---|---|
| `noise` | Gaussian error (σ = noise) added to each node's estimated distance, drawn once per trial | with an exact heuristic GBFS and A\* behave almost identically; noise separates them |
| `detect_prob` | each decoy is independently "recognised" with this probability per trial; a recognised decoy is avoided, not expanded | honeypots are imperfect |
| `lure` | decoys *look* this much closer to the goal | honeypots are bait |
| `trials` | Monte Carlo repetitions (used only when noise or detect > 0) | turns a single run into an expected score |
| `seed` | base seed; trial `t` uses `"{seed}:{t}:noise"` / `":detect"` streams | reproducibility; the same noise draw is shared by GBFS, A\* and every entry in a trial (common random numbers), so comparisons between them are paired |

All zeros reproduces the original deterministic, perfect-knowledge attacker
exactly (verified against the original midterm code: 384 searches covering
every placement of 0–3 decoys, identical outcomes, paths, costs and replay events). `AttackerModel` validates itself on construction,
including rejecting NaN and infinity, so an invalid model cannot exist.

An entry point that is itself a recognised decoy is avoided like any other
recognised decoy; with nowhere else to start, the run ends as "No route found".
(The default topology forbids decoys on entry points, so this only matters for
custom setups.)

## Unreachable nodes

Distances are BFS from the real asset; a node with no path to it has `h = ∞`.
Such nodes are never pushed onto the frontier or expanded. If an *entry point*
is itself unreachable the run ends immediately as **"No route found"** with an
explicit `unreachable (no path to asset)` status in the replay. Consequences:

- A decoy placed in a component the asset cannot be reached from will **not**
  capture an attacker there (previously it could).
- Such an entry scores −10 every run regardless of the defender, which can
  distort a score. `validate_topology` does not reject disconnected graphs; the
  Topology Builder warns about them instead.

## Benchmark methodology

- **Seed per optimiser.** Hill Climbing and Simulated Annealing are randomised,
  so one run proves little. Each gets `--seeds` seeds (1…N) and the table reports
  mean ± SD over them.
- **Cache cleared per seed.** Evaluations are memoised (the cache key includes
  the topology version). Without clearing, later seeds would reuse earlier
  seeds' work and "unique evals" and time would not be comparable. "Unique evals"
  is the cache size at the end of a run; the cache still works *within* a run,
  which is a legitimate part of each algorithm's cost.
- **No warm-up run.** I tested one (6 fresh processes each way); the first timed
  row was 0.19–0.21 s with and without it, so it was removed rather than kept as
  unexplained code. **Treat times as indicative** — they are wall-clock, single
  machine, no repeated-measures statistics.
- **Reaches opt. score** = share of runs whose final *score* ≥ the exhaustive
  optimum (within 1e-9). Placements that tie all count, so it does **not** mean
  "found the same placement". It is `n/a` when the search space exceeds the
  exhaustive limit (3000 placements) and no optimum is known.
- **Random row.** The baseline scores *one* random placement per draw (100
  draws, seed **17** by default, configurable with `--baseline-seed`). It is a
  floor, not a competitor with the same effort as the optimisers, which report
  the best placement they found. A fairer "best of N random placements at equal
  evaluation budget" baseline is not implemented.
- **Degenerate budgets.** With budget 0 or "all eligible nodes" there is exactly
  one placement; the report says so, and Simulated Annealing returns it
  immediately and explains why in its `notes`.

## What was tested

`python main.py --selftest` (or `python test_decoy_nexus.py`, or `pytest`) runs **33 tests**:

- **Search & scoring** — no decoys ⇒ full compromise; decoys on every neighbour of
  the asset ⇒ 100% capture; A\* never costs more than GBFS with an exact
  heuristic; event recording does not change results; runs are reproducible.
- **Optimisers** — Hill Climbing reaches the exhaustive optimum on the default
  network; Simulated Annealing returns a valid placement and reports degenerate
  budgets; the tie-breaking rule above.
- **Attacker model** — invalid models (negative, NaN, inf, out-of-range) are
  rejected at construction; `detect = 0` matches the default model;
  `detect = 1` defeats decoys; `detect = 0.5` yields *both* captures and misses;
  capture rate is non-increasing as detect goes 0 → 1.
- **Regression tests for each fix** — cache key includes the topology version;
  unreachable entries are reported, not expanded; entry decoys respect
  detection; frontier entries carry `f` matching each algorithm; the benchmark
  table labels ties; the baseline seed is a parameter.
- **Topology** — cache is cleared on topology change; random topologies are valid
  and connected; the draft model (add/remove/connect/entry/asset, symmetric
  edges, validation, unreachable-entry warning, round-trip of the default network).

I checked that the eight regression tests **fail on the pre-fix code** (they do),
so they are not vacuous. The remaining new tests cover previously untested
behaviour rather than defects.

The browser dashboard and its local HTTP API are exercised separately from the
unit tests. Start the dashboard with `python main.py`; use `--no-browser` when
running in a headless environment.

### What was NOT tested

- Visual layout (clipping, spacing, resizing, high-DPI) — only checked by eye on
  one screenshot.
- Windows/macOS behaviour. Right-click is `Button-3`, which is *not* the
  secondary button on macOS Tk; there use the *Remove selected* button or `Delete`.
- Node dragging (not implemented), undo/redo (not implemented).
- Performance beyond ~24 nodes / ~1,100 placements.
- Statistical significance of any Monte Carlo comparison; no confidence intervals.
- No CI, no coverage measurement, no property-based tests, no Python version
  matrix.
- That the scoring weights or attacker parameters resemble anything real.

## Known limitations

- **Toy scale and toy rules.** 11 nodes by default; capture on touch; one attacker at
  a time; undirected, unweighted edges; no time, no cost of detection.
- **I could not make the heuristic optimisers fail.** On every configuration I tried,
  including a 24-node network with 1,140 placements and a noisy, high-detection
  attacker, Hill Climbing and Simulated Annealing reached the optimal score on
  all 10 seeds. So the evidence shows they are *cheaper* (648 and 193 unique
  evaluations vs 1,140, i.e. ~5 s and ~1.5 s vs ~10 s), **not** that they are
  needed for correctness. The landscape is probably easy; a harder one would be
  needed to show restarts or annealing earning their keep.
- **Cache key = version, not content.** The key includes `topology.VERSION`, which
  `apply_topology` bumps. Mutating `NETWORK` directly without `apply_topology`
  would still go unnoticed. The rule is: *all topology changes go through
  `apply_topology`.* (A content fingerprint would close this; not done.)
- **Disconnected entries distort scores** (see unreachable nodes).
- **The cache is bounded only by a 50,000-entry flush**, and cached evaluation dicts
  are shared objects that callers must not mutate.
- Attacker parameters (Gaussian noise, independent per-decoy detection) are
  conveniences, not empirically grounded.

## Scope

The original midterm requirements were: **GBFS, A\*, Hill Climbing, an exact
baseline comparison, animated replay, and metrics.** All of those are preserved
unchanged. The following were added afterwards and are **beyond the original
academic scope**:

- Simulated Annealing
- Monte Carlo trials and the attacker-realism model (noise / detect / lure)
- Random topology generation and the optimiser benchmark
- The visual Topology Builder
- The portfolio fixes and the test additions

They are optional and off by default: with all attacker-model values at 0 the
program behaves as the original midterm version, which is checked against the
original code.

For the reasoning behind each decision, see [DEFENSE.md](DEFENSE.md). For the
exact code changes, see [PATCHES.md](PATCHES.md) (written against the earlier
single-file version, kept in `legacy_single_file/`).
