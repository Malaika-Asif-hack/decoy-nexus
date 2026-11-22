"""Local web dashboard server for Decoy Nexus.

Serves dashboard/index.html and a small JSON API that wraps the existing
simulation code (attacker, evaluation, optimizers, experiments). Standard
library only. It binds to 127.0.0.1 and rejects foreign Host headers, so the
simulator is never exposed to the network.

    python main.py                 # opens the dashboard in your browser
    python main.py --port 8765 --no-browser
"""

from __future__ import annotations

import json
import math
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import config
import topology as topo
from attacker import AttackerModel, describe_model, run_search
from evaluation import cache_size, clear_cache, evaluate_placement
from experiments import compare_optimizers
from optimizers import (check_budget, exhaustive_placement, hill_climb_placement,
                        simulated_annealing_placement)
from topology import apply_topology, generate_random_topology, snapshot_topology
from topology_io import payload_from_csv, payload_from_json, topology_payload

INDEX = Path(__file__).with_name("dashboard") / "index.html"
EXHAUSTIVE_LIMIT = 5000          # refuse exact search beyond this many placements
MAX_BODY = 2_000_000             # bytes; imported topologies are small
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}

_lock = threading.Lock()         # the topology is global, swappable state
_DEFAULT_TOPOLOGY = snapshot_topology()


class ApiError(Exception):
    """A problem with the request that the user can fix."""


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def clean(value):
    """Make a value JSON-safe: inf/NaN -> None, tuples/sets -> lists."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = sorted(value) if isinstance(value, (set, frozenset)) else value
        return [clean(v) for v in items]
    return value


def read_model(raw) -> AttackerModel:
    raw = raw or {}
    try:
        return AttackerModel(
            noise=float(raw.get("noise", 0)), detect_prob=float(raw.get("detect_prob", 0)),
            lure=float(raw.get("lure", 0)), trials=int(raw.get("trials", 1)),
            seed=int(raw.get("seed", 0)))
    except (TypeError, ValueError) as exc:
        raise ApiError(str(exc) or "Attacker model fields must be numbers.") from exc


def read_int(body: dict, key: str, default: int, minimum: int = 0) -> int:
    try:
        value = int(body.get(key, default))
    except (TypeError, ValueError):
        raise ApiError(f"{key} must be an integer.")
    if value < minimum:
        raise ApiError(f"{key} must be at least {minimum}.")
    return value


def read_decoys(body: dict) -> list[str]:
    decoys = body.get("decoys", [])
    if not isinstance(decoys, list) or any(not isinstance(d, str) for d in decoys):
        raise ApiError("decoys must be a list of node names.")
    bad = sorted(set(decoys) - set(topo.ELIGIBLE_DECOYS))
    if bad:
        raise ApiError(f"Not eligible decoy locations: {', '.join(bad)}.")
    return sorted(set(decoys))


def read_budget(body: dict) -> int:
    budget = read_int(body, "budget", config.DECOY_BUDGET)
    try:
        check_budget(budget)
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    return budget


def search_view(result: dict) -> dict:
    return clean(result)


def evaluation_view(ev: dict) -> dict:
    """Summarise an evaluation: totals, per-algorithm stats and an entry x algorithm matrix."""
    cells: dict[tuple[str, str], dict] = {}
    for r in ev["results"]:
        cell = cells.setdefault((r["start"], r["algorithm"]),
                                {"runs": 0, "capture": 0, "compromise": 0, "no_route": 0,
                                 "explored": 0, "cost": 0})
        cell["runs"] += 1
        cell["explored"] += r["explored"]
        cell["cost"] += r["cost"]
        key = {"Captured by decoy": "capture", "Real asset compromised": "compromise"}.get(
            r["outcome"], "no_route")
        cell[key] += 1
    matrix = [{"entry": e, "algorithm": a, **c} for (e, a), c in sorted(cells.items())]
    return clean({
        "score": ev["score"], "captures": ev["captures"], "compromises": ev["compromises"],
        "no_routes": ev["no_routes"], "total": ev["total"],
        "capture_rate": ev["capture_rate"], "compromise_rate": ev["compromise_rate"],
        "no_route_rate": 100 * ev["no_routes"] / ev["total"] if ev["total"] else 0,
        "by_algorithm": ev["by_algorithm"], "matrix": matrix,
    })


def state_view() -> dict:
    return clean({
        "topology": topology_payload(),
        "version": topo.VERSION,
        "default_budget": min(config.DECOY_BUDGET, len(topo.ELIGIBLE_DECOYS)),
        "weights": {"capture": config.W_CAPTURE, "compromise": config.W_COMPROMISE,
                    "no_route": config.W_NO_ROUTE, "decoy_cost": config.W_DECOY_COST},
        "search_space": {str(k): math.comb(len(topo.ELIGIBLE_DECOYS), k)
                         for k in range(len(topo.ELIGIBLE_DECOYS) + 1)},
    })


# ---------------------------------------------------------------------------
# endpoints (each takes the parsed JSON body and returns a JSON-able dict)
# ---------------------------------------------------------------------------
def api_state(_body):
    return state_view()


def api_attack(body):
    algorithm, start = body.get("algorithm", "GBFS"), body.get("start")
    if start not in topo.ENTRY_NODES:
        raise ApiError(f"Start must be one of: {', '.join(topo.ENTRY_NODES)}.")
    model, decoys = read_model(body.get("model")), read_decoys(body)
    try:
        result = run_search(start, algorithm, decoys, model=model)
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    return {"result": search_view(result), "model": describe_model(model)}


def api_compare(body):
    start = body.get("start")
    if start not in topo.ENTRY_NODES:
        raise ApiError(f"Start must be one of: {', '.join(topo.ENTRY_NODES)}.")
    model, decoys = read_model(body.get("model")), read_decoys(body)
    return {"results": {a: search_view(run_search(start, a, decoys, model=model))
                        for a in ("GBFS", "A*")}, "model": describe_model(model)}


def api_evaluate(body):
    model, decoys = read_model(body.get("model")), read_decoys(body)
    ev = evaluate_placement(decoys, model=model)
    baseline = evaluate_placement((), model=model)
    return {"evaluation": evaluation_view(ev), "baseline_score": baseline["score"],
            "model": describe_model(model)}


def api_optimize(body):
    method = body.get("method", "hill")
    budget, model = read_budget(body), read_model(body.get("model"))
    seed = read_int(body, "seed", 7)
    clear_cache()
    started = time.perf_counter()
    trace: list = []
    note = None
    try:
        if method == "hill":
            restarts = read_int(body, "restarts", 12, 1)
            placement, ev, count = hill_climb_placement(budget, restarts, seed, model, trace=trace)
            label = "Hill climbing"
        elif method == "anneal":
            iterations = read_int(body, "iterations", 300, 1)
            notes: list[str] = []
            placement, ev, count = simulated_annealing_placement(
                budget, iterations, seed, model=model, notes=notes)
            note = notes[0] if notes else None
            label = "Simulated annealing"
        elif method == "exact":
            space = math.comb(len(topo.ELIGIBLE_DECOYS), budget)
            if space > EXHAUSTIVE_LIMIT:
                raise ApiError(f"Exact search would check {space:,} placements "
                               f"(limit {EXHAUSTIVE_LIMIT:,}). Use hill climbing or annealing.")
            placement, ev, count = exhaustive_placement(budget, model)
            label = "Exact search"
        else:
            raise ApiError("method must be 'hill', 'anneal' or 'exact'.")
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    seconds = time.perf_counter() - started
    unique_evals = cache_size()      # before the baseline run adds its own entry
    baseline = evaluate_placement((), model=model)
    return {"label": label, "placement": list(placement), "evaluation": evaluation_view(ev),
            "baseline_score": baseline["score"], "evaluations": count, "unique_evals": unique_evals,
            "seconds": seconds, "trace": trace, "note": note, "budget": budget,
            "model": describe_model(model)}


def api_benchmark(body):
    budget, model = read_budget(body), read_model(body.get("model"))
    seeds = read_int(body, "seeds", 6, 1)
    rows = compare_optimizers(budget=budget, model=model, seeds=min(seeds, 20))
    return {"rows": clean(rows), "budget": budget, "model": describe_model(model),
            "search_space": math.comb(len(topo.ELIGIBLE_DECOYS), budget)}


def _commit(args) -> dict:
    try:
        apply_topology(*args)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        raise ApiError(str(exc) or "The topology data is malformed.") from exc
    clear_cache()
    return state_view()


def api_topology_apply(body):
    fmt = body.get("format", "json")
    try:
        if fmt == "csv":
            args = payload_from_csv(str(body.get("text", "")))
        else:
            payload = body.get("payload")
            if payload is None and "text" in body:
                payload = json.loads(body["text"])
            args = payload_from_json(payload)
    except json.JSONDecodeError as exc:
        raise ApiError(f"Invalid JSON: {exc}") from exc
    except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        raise ApiError(str(exc) or "The topology data is malformed.") from exc
    return _commit(args)


def api_topology_random(body):
    nodes, seed = read_int(body, "nodes", 14, 7), read_int(body, "seed", 1)
    if nodes > 60:
        raise ApiError("Random networks are limited to 60 nodes.")
    try:
        return _commit(generate_random_topology(nodes, seed))
    except ValueError as exc:
        raise ApiError(str(exc)) from exc


def api_topology_reset(_body):
    return _commit(_DEFAULT_TOPOLOGY)


ROUTES = {
    "/api/state": api_state, "/api/attack": api_attack, "/api/compare": api_compare,
    "/api/evaluate": api_evaluate, "/api/optimize": api_optimize,
    "/api/benchmark": api_benchmark, "/api/topology/apply": api_topology_apply,
    "/api/topology/random": api_topology_random, "/api/topology/reset": api_topology_reset,
}


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "DecoyNexus/1.0"

    def log_message(self, fmt, *args):   # keep the terminal quiet
        pass

    def _host_ok(self) -> bool:
        raw = self.headers.get("Host") or ""
        host = "[::1]" if raw.startswith("[") else raw.rsplit(":", 1)[0]
        return host in ALLOWED_HOSTS

    def _send(self, status: int, payload: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, status: int, data: dict):
        self._send(status, json.dumps(data, allow_nan=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"error": "Forbidden host."})
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                return self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            except OSError:
                return self._json(500, {"error": f"Missing {INDEX}."})
        if path == "/api/export":
            with _lock:
                body = json.dumps(clean(topology_payload()), indent=2).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Disposition", 'attachment; filename="topology.json"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path == "/api/state":
            with _lock:
                return self._json(200, api_state({}))
        self._json(404, {"error": "Not found."})

    def do_POST(self):
        if not self._host_ok():
            return self._json(403, {"error": "Forbidden host."})
        route = ROUTES.get(self.path.split("?", 1)[0])
        if route is None:
            return self._json(404, {"error": "Not found."})
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json(415, {"error": "Content-Type must be application/json."})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._json(413, {"error": "Request too large."})
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ApiError("Request body must be a JSON object.")
            with _lock:
                data = route(body)
            self._json(200, data)
        except ApiError as exc:
            self._json(400, {"error": str(exc)})
        except json.JSONDecodeError:
            self._json(400, {"error": "Request body is not valid JSON."})
        except Exception as exc:         # never leak a traceback to the page
            self._json(500, {"error": f"Unexpected error: {type(exc).__name__}: {exc}"})


def serve(port: int = 8765, open_browser: bool = True) -> None:
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as exc:
        raise SystemExit(f"Cannot listen on port {port}: {exc}. Try --port <other>.")
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"Decoy Nexus dashboard running at {url}   (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
