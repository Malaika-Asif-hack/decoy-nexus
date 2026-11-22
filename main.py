"""
Decoy Nexus — AI Honeypot Placement Simulator (educational; no real networks).

    python main.py                                   # web dashboard (opens your browser)
    python main.py --selftest                        # unit tests
    python main.py --benchmark --noise 1.0 --detect 0.3 --lure 1.0 --trials 40
    python main.py --benchmark --random 20 --budget 4
"""

from __future__ import annotations

import argparse
import sys

from attacker import AttackerModel
from config import DECOY_BUDGET
from experiments import benchmark_report
from topology import apply_topology, generate_random_topology, snapshot_topology


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Decoy Nexus — AI honeypot placement simulator")
    p.add_argument("--port", type=int, default=8765, help="dashboard port (default 8765)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    p.add_argument("--selftest", action="store_true", help="run the unit tests and exit")
    p.add_argument("--benchmark", action="store_true", help="print an optimiser/algorithm comparison and exit")
    p.add_argument("--budget", type=int, default=DECOY_BUDGET)
    p.add_argument("--noise", type=float, default=0.0, help="attacker heuristic noise (std-dev)")
    p.add_argument("--detect", type=float, default=0.0, help="probability the attacker spots a decoy")
    p.add_argument("--lure", type=float, default=0.0, help="how much closer to the goal decoys look")
    p.add_argument("--trials", type=int, default=30, help="Monte Carlo trials per evaluation")
    p.add_argument("--seeds", type=int, default=10, help="optimiser seeds for the benchmark")
    p.add_argument("--seed", type=int, default=0, help="attacker-model seed")
    p.add_argument("--baseline-seed", type=int, default=17,
                   help="seed of the random-placement baseline (default 17, see README)")
    p.add_argument("--random", type=int, default=0, metavar="N",
                   help="benchmark on a random N-node network instead of the default one")
    p.add_argument("--topo-seed", type=int, default=1, help="seed for --random")
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)

    if args.selftest:
        from test_decoy_nexus import run_self_tests
        sys.exit(0 if run_self_tests() else 1)

    if args.benchmark:
        model = AttackerModel(args.noise, args.detect, args.lure, args.trials, args.seed)
        saved = snapshot_topology()
        try:
            if args.random:
                apply_topology(*generate_random_topology(args.random, args.topo_seed))
            print(benchmark_report(budget=args.budget, model=model, seeds=args.seeds,
                                   random_seed=args.baseline_seed))
        finally:
            apply_topology(*saved)
        return

    from dashboard_server import serve
    serve(port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
