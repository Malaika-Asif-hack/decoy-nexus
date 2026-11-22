# Defending Decoy Nexus — interview Q&A

One honest paragraph per question. Every number below comes from a run of this
code (`--benchmark`), and where the evidence is weak the answer says so. That is
deliberate: an interviewer who probes a claim should find that it holds.

---

### 1. Why GBFS *and* A\*? When would each be useful?

They model two attacker temperaments. **GBFS** orders the frontier by `h(n)` alone:
it heads straight for what *looks* closest, which is fast and cheap but gives no
optimality guarantee. **A\*** orders by `g(n) + h(n)`, so it also accounts for the
distance already travelled, and with an admissible, consistent heuristic it
returns a shortest path. Here, with exact BFS distances as `h`, both find
shortest paths, but A\* explores more nodes (with a noisy attacker: 4.30 vs 3.74
on average, path cost 3.46 vs 3.57). For the defender, the point is that a
placement should hold up against *both* a hurried attacker and a methodical one.
Caveat to volunteer: once I add noise the heuristic is no longer admissible, so
A\*'s optimality guarantee no longer strictly applies — it just still tends to
find shorter paths.

### 2. Why Hill Climbing instead of exhaustive search?

Exhaustive search is exact, and I use it as ground truth — it is how I *know*
Hill Climbing is right. But it costs C(n, k) placements, each needing
entries × algorithms × trials searches. On a 24-node network with budget 3
(1,140 placements) exhaustive took ~10 s, Hill Climbing ~5 s using 648 unique
evaluations. Hill Climbing swaps one decoy at a time, always moves to the best
neighbour, and uses random restarts to dodge local optima. The honest limit: on
every instance I tried, Hill Climbing reached the optimal score on all 10 seeds,
so I have shown it is *cheaper*, not that it is *necessary*. I would need a
harder landscape to show restarts matter.

### 3. Why add Simulated Annealing at all?

Hill Climbing can only ever go uphill, so it gets stuck in local optima and needs
restarts to recover. Simulated Annealing accepts a worse placement with
probability `exp(Δ/T)` while the temperature `T` cools, which lets it escape
without restarts. On the 24-node case it reached the same optimal score with 193
unique evaluations (~1.5 s) against Hill Climbing's 648. It is **outside the
original midterm scope** — a bonus I documented as such — and I make no claim
that the problem needs it; on these instances it is just the cheapest method
that is still right. With budget 0 or "all nodes" there is only one placement, so
it returns immediately and says why instead of silently doing nothing.

### 4. Why weight compromise more than capture?

Because the two outcomes are not symmetric: a compromise is the failure the whole
system exists to prevent, while a capture is the benefit. So capture is +100 and
compromise −150, with "no route" at −10 and −5 per decoy. These are **judgement
calls, not calibrated values**, and I say so in the README. They are named
constants so a sensitivity check is a one-line edit. A real consequence I can
explain: a coin-flip between capture and compromise is worth −25 per run, which
is *worse* than a certain "no route" (−10), so the optimiser prefers placements
that reliably block over ones that gamble. The per-decoy cost is irrelevant at a
fixed budget.

### 5. Why the attacker model with noise / detect / lure?

With a perfect-knowledge attacker the problem collapses: GBFS and A\* behave
almost identically, and the best placement is essentially a vertex cut — decoys on
every route between the entry points and the asset (e.g. both neighbours of the
asset) — which a perfect-knowledge attacker walks straight into. Real attackers have
imperfect information (`noise`), real honeypots are imperfect (`detect`) and are
designed as bait (`lure`). Making these parameters turns one deterministic run
into an *expected* score estimated by Monte Carlo (`trials`), with fixed seeds
so every result is reproducible, and with the same noise draw shared across
algorithms and entry points within a trial so comparisons are paired. The
limitation: the parameters are conveniences (Gaussian noise, independent
detection), not fitted to data. All-zero parameters reproduce the original model
exactly, which I verified against the original code.

### 6. Why clear the evaluation cache per seed in the benchmark?

Evaluations are memoised, and that is a legitimate speed-up *inside* one
optimiser run. But if the cache survived between seeds, later seeds would reuse
earlier seeds' work, and the "unique evals" and time columns would stop being
comparable between methods. So each run starts cold and "unique evals" is simply
the cache size at the end. Related: the cache key includes the topology version,
so an entry computed on one network can never be returned for another. I also
tried a warm-up run to stabilise timing and found no measurable effect (0.19–0.21 s
either way over 6 fresh processes), so I removed it instead of keeping code I
could not justify. Timings are indicative, not rigorous.

### 7. Why is the random baseline seeded to 17?

It is arbitrary — a fixed seed so the table is reproducible — and I did not tune
it to flatter the optimisers. It is now a parameter (`--baseline-seed`), so
anyone can vary it. The important thing to be upfront about is what the row
*means*: it scores **one** random placement per draw (100 draws), whereas the
optimisers report the best placement they *found*. So it is a floor that shows
the problem is not trivial (mean 94 vs 557 optimal; it reaches the optimal score
in 6% of draws), not a like-for-like competitor. A "best of N random placements
at equal evaluation budget" baseline would be fairer and is not implemented.

### 8. What is the tie-breaking rule?

Deterministic, but not one rule — four, in different places. Neighbours are
expanded in sorted node-name order; equal frontier priorities pop first-in
first-out; exhaustive search keeps the *first* best placement in
`itertools.combinations` order over the eligible list; and Hill Climbing sorts
neighbours by `(score, placement)` descending, so among equal scores it prefers
the lexicographically *largest* placement and only moves on a strict
improvement. Consequence, which I would demonstrate: on the default network four
placements tie at 590, and exhaustive search returns `('WebServer', 'Application')`
while Hill Climbing returns `('CustomerRecords', 'WebServer')`. Both are optimal.
That is why the benchmark column is called "Reaches opt. score" and compares
scores rather than placements; there is a test pinning the exhaustive rule.

### 9. What happens on unreachable nodes?

Distances are BFS from the real asset, so a node with no path to it gets
`h = ∞`. Such nodes are never pushed onto the frontier or expanded; if an *entry
point* is unreachable, the run ends immediately as "No route found" with an
explicit `unreachable (no path to asset)` status in the replay. Two honest
points. First, on a validated undirected graph an unreachable node's neighbours
are also unreachable, so the "poisoned expansion" scenario I originally worried
about cannot actually happen; the real effect of the fix is that a decoy in a
disconnected component no longer "captures" an attacker who could never head
for the asset. Second, such an entry then scores −10 every run whatever the
defender does, and `validate_topology` still accepts disconnected graphs — the
Topology Builder warns about them instead.

---

## The weak points an interviewer is likely to find (know them first)

- **The scale is a toy.** 11 nodes by default; the largest I benchmarked was 24
  nodes / 1,140 placements. I have no evidence about large networks.
- **I never found an instance where the optimisers fail.** The evidence supports
  "cheaper", not "necessary". Say it before they do.
- **Weights and attacker parameters are not calibrated** to any real data.
- **The cache key tracks the topology *version*, not its content.** All topology
  changes must go through `apply_topology`; a direct mutation would still be
  missed.
- **Timings are single-machine wall-clock** with no repeated-measures statistics.
- **GUI testing is a scripted run on a virtual display**, not a CI suite, and it
  was checked visually on one screenshot only.
- **Several features are beyond the original spec** (Simulated Annealing, Monte
  Carlo, random topologies, the builder). They are optional, off by default, and
  documented as out of scope — the graded core is unchanged.
