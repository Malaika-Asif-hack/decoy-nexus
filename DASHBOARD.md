# Decoy Nexus dashboard

    python main.py                  # starts the dashboard and opens your browser
    python main.py --port 9000 --no-browser

No new dependencies: the server is Python's standard library and the page is one
self-contained HTML file. It listens on 127.0.0.1 only.

## Layout
- **Left rail**: attack settings, defense (budget, optimizer), attacker model with presets.
- **KPI strip**: score, capture, compromise, nodes explored, path cost. Recomputed live
  whenever you change decoys, the attacker model or the topology.
- **Network map**: click a host to place or remove a decoy. Run an attack to replay it
  step by step (buttons, slider, or arrow keys); the inspector shows g, h, f, the
  neighbours checked and the frontier.
- **Tabs**: Entry points (outcomes per entry and algorithm), Search log, Optimizer runs,
  Benchmark, Topology (JSON import/export/editor, random network, restore default).
- **Edit topology**: move, add and connect nodes on the map, set entries and the asset.

## Files
- `dashboard_server.py` JSON API over attacker / evaluation / optimizers / experiments
- `dashboard/index.html` the interface
- `topology_io.py` import/export parsing used by the dashboard for topology files
- `main.py` now starts the dashboard by default; every other flag is unchanged
