"""Tkinter dashboard. Imports tkinter eagerly, so main.py only loads this module when needed."""

from __future__ import annotations

import csv
import json
import math
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import topology as topo
from attacker import AttackerModel, describe_model, run_search
from config import DECOY_BUDGET
from experiments import benchmark_report
from optimizers import exhaustive_placement, hill_climb_placement
from theme import (BG, BLUE, BLUE_HOVER, BORDER, CANVAS_BG, GREEN, INK, INPUT_BG,
                   MUTED, NODE, ORANGE, OUTPUT_BG, OUTPUT_TEXT, PANEL, PANEL2, PURPLE,
                   RED, ROUTE, TEXT)
from topology import apply_topology
from topology_builder import TopologyBuilder
from topology_draft import TopologyDraft


NODE_STATE_COLORS = {
    "NORMAL": {"fill": "#252E39", "outline": NODE, "badge": ""},
    "UNDER_ATTACK": {"fill": "#1B2E3A", "outline": BLUE, "badge": "⚡"},
    "DETECTED": {"fill": "#3A3520", "outline": "#E0B84C", "badge": "!"},
    "COMPROMISED": {"fill": "#3A1E22", "outline": RED, "badge": "⚠"},
    "CAPTURED": {"fill": "#3A2C1B", "outline": ORANGE, "badge": "🔒"},
    "BLOCKED": {"fill": "#1E3326", "outline": GREEN, "badge": "✓"},
}


class DecoyNexusApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Decoy Nexus | AI Honeypot Placement Simulator")
        # Fit the available desktop instead of opening wider than smaller monitors.
        screen_w = max(960, self.root.winfo_screenwidth() - 40)
        screen_h = max(700, self.root.winfo_screenheight() - 80)
        self.root.geometry(f"{min(1360, screen_w)}x{min(900, screen_h)}")
        self.root.minsize(900, 620)
        self.root.configure(bg=BG)

        self.decoys: set[str] = set()
        self.last_results: list[dict] = []
        self.optimizer_comparison: dict[str, dict] = {}
        self.last_path: list[str] = []
        self.metric_vars: dict[str, tk.StringVar] = {}
        self.replay_events: list[dict] = []
        self.replay_index = -1
        self.replay_results: dict[str, dict] = {}
        self.replay_after_id = None
        self.replay_playing = False
        self._event_rows: set[tuple] = set()
        self._toast_events: set[tuple] = set()
        self.selected_node: str | None = None
        self.header_status_var = tk.StringVar(value="IDLE · READY")
        self.replay_speed_var = tk.StringVar(value="750 ms")
        self.active_replay_event = {}
        self.seed_var = tk.StringVar(value="7")
        self.budget_var = tk.StringVar(value=str(DECOY_BUDGET))
        self.restarts_var = tk.StringVar(value="12")
        self.noise_var = tk.StringVar(value="0.0")
        self.detect_var = tk.StringVar(value="0.0")
        self.lure_var = tk.StringVar(value="0.0")
        self.trials_var = tk.StringVar(value="30")

        self._configure_style()
        self._build_ui()
        self._draw_network()
        self._update_metrics([], "Ready. Place decoys or run a simulation.")
        self._draw_chart([], [])

    def _configure_style(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "TCombobox", fieldbackground=PANEL2, background=PANEL2,
            foreground=TEXT, arrowcolor=BLUE, padding=6,
        )
        style.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TEXT)])
        style.configure("TButton", padding=7, font=("Segoe UI", 9, "bold"), background=PANEL2, foreground=TEXT)
        style.map("TButton", background=[("active", BORDER)])
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT)

    def _build_ui(self):
        """Build a calmer, task-first interface; advanced controls stay collapsed until needed."""
        shell = tk.Frame(self.root, bg=BG)
        shell.pack(fill="both", expand=True)
        self.scroll_canvas = tk.Canvas(shell, bg=BG, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(shell, orient="vertical", command=self.scroll_canvas.yview)
        self.scroll_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.scroll_canvas.pack(side="left", fill="both", expand=True)
        self.ui_content = tk.Frame(self.scroll_canvas, bg=BG)
        self._scroll_window = self.scroll_canvas.create_window((0, 0), window=self.ui_content, anchor="nw")
        self.ui_content.bind("<Configure>", lambda _e: self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all")))
        self.scroll_canvas.bind("<Configure>", lambda e: self.scroll_canvas.itemconfigure(self._scroll_window, width=e.width))
        self.scroll_canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.scroll_canvas.bind_all("<Button-4>", lambda _e: self.scroll_canvas.yview_scroll(-3, "units"))
        self.scroll_canvas.bind_all("<Button-5>", lambda _e: self.scroll_canvas.yview_scroll(3, "units"))

        # Header: one strong identity, one status pill, no explanatory wall of text.
        header = tk.Frame(self.ui_content, bg=BG)
        header.pack(fill="x", padx=24, pady=(18, 14))
        identity = tk.Frame(header, bg=BG)
        identity.pack(side="left", fill="x", expand=True)
        tk.Label(identity, text="THE DECOY NEXUS", font=("Segoe UI", 22, "bold"),
                 bg=BG, fg=INK).pack(anchor="w")
        tk.Label(identity, text="DEFENSIVE SECURITY PLATFORM     /     ATTACK-PATH ANALYSIS",
                 font=("Segoe UI", 8, "bold"), bg=BG, fg=BLUE).pack(anchor="w", pady=(3, 0))
        status = tk.Frame(header, bg=PANEL2, padx=12, pady=8)
        status.pack(side="right", anchor="center")
        tk.Label(status, text="●", font=("Segoe UI", 10, "bold"), bg=PANEL2, fg=GREEN).pack(side="left", padx=(0, 7))
        tk.Label(status, textvariable=self.header_status_var, font=("Segoe UI", 8, "bold"),
                 bg=PANEL2, fg=TEXT).pack(side="left")

        # The main command bar is deliberately limited to the three common tasks.
        command = tk.Frame(self.ui_content, bg=PANEL, padx=14, pady=12,
                           highlightbackground=BORDER, highlightthickness=1)
        command.pack(fill="x", padx=24, pady=(0, 14))
        selector = tk.Frame(command, bg=PANEL)
        selector.pack(side="left", padx=(0, 18))
        tk.Label(selector, text="SEARCH", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 4))
        pickers = tk.Frame(selector, bg=PANEL)
        pickers.pack(anchor="w")
        self.algorithm_var = tk.StringVar(value="GBFS")
        ttk.Combobox(pickers, textvariable=self.algorithm_var, values=["GBFS", "A*"],
                     state="readonly", width=7).pack(side="left", padx=(0, 8))
        self.start_var = tk.StringVar(value="Internet")
        self.start_combo = ttk.Combobox(pickers, textvariable=self.start_var, values=topo.ENTRY_NODES,
                                        state="readonly", width=13)
        self.start_combo.pack(side="left")
        tk.Frame(command, bg=BORDER, width=1).pack(side="left", fill="y", padx=(0, 16))

        actions = tk.Frame(command, bg=PANEL)
        actions.pack(side="left", fill="x", expand=True)
        tk.Button(actions, text="▶  Run attack", command=self.run_attack, bg=BLUE, fg="#ffffff",
                  activebackground=BLUE_HOVER, activeforeground="#ffffff", relief="flat", bd=0,
                  padx=18, pady=11, font=("Segoe UI", 10, "bold"), cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(actions, text="Compare algorithms", command=self.compare_algorithms,
                  bg=PANEL2, fg=TEXT, activebackground=BORDER, relief="flat", bd=0,
                  padx=13, pady=11, font=("Segoe UI", 9, "bold"), cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(actions, text="Optimize placement", command=self.optimize_hill_climb,
                  bg=GREEN, fg="#172019", activebackground=GREEN, relief="flat", bd=0,
                  padx=13, pady=11, font=("Segoe UI", 9, "bold"), cursor="hand2").pack(side="left")
        utility_bar = tk.Frame(self.ui_content, bg=BG)
        utility_bar.pack(fill="x", padx=24, pady=(0, 8))
        tk.Label(utility_bar, text="Configure the model only when you need to.", bg=BG, fg=MUTED,
                 font=("Segoe UI", 8)).pack(side="left")
        tk.Button(utility_bar, text="⚙  Settings & topology", command=self.toggle_advanced,
                  bg=PANEL2, fg=TEXT, activebackground=BORDER, relief="flat", bd=0,
                  padx=12, pady=7, font=("Segoe UI", 8, "bold"), cursor="hand2").pack(side="right")

        # Advanced controls are available, but do not dominate the first screen.
        self.advanced_visible = False
        self.advanced_panel = tk.Frame(self.ui_content, bg=PANEL, padx=14, pady=12,
                                       highlightbackground=BORDER, highlightthickness=1)
        tk.Label(self.advanced_panel, text="EXPERIMENT SETTINGS", bg=PANEL, fg=INK,
                 font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 18), pady=(0, 8))
        self._advanced_controls = tk.Frame(self.advanced_panel, bg=PANEL)
        self._advanced_controls.grid(row=0, column=1, sticky="ew")
        self.advanced_panel.columnconfigure(1, weight=1)

        def field(parent, label, variable, width=6):
            wrap = tk.Frame(parent, bg=PANEL)
            wrap.pack(side="left", padx=(0, 12))
            tk.Label(wrap, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 7, "bold")).pack(anchor="w", pady=(0, 3))
            tk.Entry(wrap, textvariable=variable, width=width, relief="flat", bd=0,
                     bg=INPUT_BG, fg=TEXT, insertbackground=TEXT,
                     highlightthickness=1, highlightbackground=BORDER).pack(ipady=5)
        field(self._advanced_controls, "HC SEED", self.seed_var)
        field(self._advanced_controls, "DECOY BUDGET", self.budget_var)
        field(self._advanced_controls, "RESTARTS", self.restarts_var)
        field(self._advanced_controls, "NOISE", self.noise_var)
        field(self._advanced_controls, "DETECT P", self.detect_var)
        field(self._advanced_controls, "LURE", self.lure_var)
        field(self._advanced_controls, "TRIALS", self.trials_var)
        tools = tk.Frame(self.advanced_panel, bg=PANEL)
        tools.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        for label, callback in (("Exact baseline", self.optimize_exhaustive),
                                 ("Benchmark", self.run_benchmark_gui),
                                 ("Import JSON / CSV", self.import_topology),
                                 ("Edit JSON", self.edit_topology),
                                 ("Visual builder", self.open_topology_builder),
                                 ("Export JSON", self.export_topology),
                                 ("Clear decoys", self.clear_decoys)):
            tk.Button(tools, text=label, command=callback, bg=PANEL2, fg=TEXT,
                      activebackground=BORDER, relief="flat", bd=0, padx=10, pady=7,
                      font=("Segoe UI", 8, "bold"), cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Label(self.advanced_panel,
                 text="Noise = heuristic error   ·   Detect P = chance a decoy is spotted   ·   Lure = decoy attractiveness",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).grid(row=2, column=0, columnspan=2, sticky="w", pady=(9, 0))

        body = tk.Frame(self.ui_content, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=(0, 14))
        body.columnconfigure(0, weight=7, uniform="main")
        body.columnconfigure(1, weight=5, uniform="main")
        body.rowconfigure(0, weight=1)

        graph_panel = tk.Frame(body, bg=PANEL, padx=14, pady=13,
                               highlightbackground=BORDER, highlightthickness=1)
        self.graph_panel = graph_panel
        graph_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        graph_head = tk.Frame(graph_panel, bg=PANEL)
        graph_head.pack(fill="x")
        tk.Label(graph_head, text="Attack-path topology", bg=PANEL, fg=INK,
                 font=("Segoe UI", 14, "bold")).pack(side="left")
        tk.Label(graph_head, text="LIVE MODEL", bg=PANEL2, fg=BLUE,
                 font=("Segoe UI", 7, "bold"), padx=8, pady=4).pack(side="right")
        tk.Label(graph_panel, text="Select a node to toggle a decoy. Entry points and the protected asset are fixed.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 9))
        self.graph_canvas = tk.Canvas(graph_panel, bg=CANVAS_BG, highlightthickness=0, height=490, bd=0)
        self.graph_canvas.pack(fill="both", expand=True)
        self.graph_canvas.bind("<Configure>", lambda _event: self._draw_network())
        self.graph_canvas.bind("<Button-1>", self._on_graph_click)
        # Compact live topology telemetry keeps graph changes visible without
        # changing the underlying topology or placement algorithms.
        self.topology_stats = tk.Frame(graph_panel, bg=PANEL2, padx=10, pady=8)
        self.topology_stats.pack(fill="x", pady=(8, 0))
        self.topology_stat_vars = {}
        for key, label in (("nodes", "NODES"), ("links", "LINKS"),
                           ("decoys", "ACTIVE DECOYS"), ("eligible", "ELIGIBLE HOSTS")):
            cell = tk.Frame(self.topology_stats, bg=PANEL2)
            cell.pack(side="left", fill="x", expand=True, padx=(0, 8))
            tk.Label(cell, text=label, bg=PANEL2, fg=MUTED,
                     font=("Segoe UI", 7, "bold")).pack(anchor="w")
            value = tk.StringVar(value="—")
            self.topology_stat_vars[key] = value
            tk.Label(cell, textvariable=value, bg=PANEL2, fg=INK,
                     font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(2, 0))
        legend = tk.Frame(graph_panel, bg=PANEL, pady=10)
        legend.pack(fill="x")
        for color, label in ((BLUE, "Entry"), (NODE, "Network node"), (ORANGE, "Decoy"), (RED, "Protected asset"), (ROUTE, "Attack route")):
            item = tk.Frame(legend, bg=PANEL)
            item.pack(side="left", padx=(0, 15))
            swatch = tk.Canvas(item, width=10, height=10, bg=PANEL, highlightthickness=0)
            swatch.pack(side="left", padx=(0, 5))
            swatch.create_oval(1, 1, 9, 9, fill=color, outline=color)
            tk.Label(item, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).pack(side="left")

        right = tk.Frame(body, bg=BG)
        self.right_panel = right
        right.grid(row=0, column=1, sticky="nsew")
        self._body_layout_mode = None
        body.bind("<Configure>", self._responsive_body_layout)
        self._responsive_body_layout(type("ResizeEvent", (), {"width": self.root.winfo_width()})())
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)

        metric_panel = tk.Frame(right, bg=PANEL, padx=13, pady=13,
                                highlightbackground=BORDER, highlightthickness=1)
        metric_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        tk.Label(metric_panel, text="Simulation metrics", bg=PANEL, fg=INK,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 9))
        metric_row = tk.Frame(metric_panel, bg=PANEL)
        metric_row.pack(fill="x")
        metric_info = [("capture", "Captured", GREEN), ("compromise", "Compromised", RED),
                       ("explored", "Nodes explored", BLUE), ("path", "Route edges", ORANGE)]
        for key, label, accent in metric_info:
            tile = tk.Frame(metric_row, bg=PANEL2, padx=10, pady=10)
            tile.pack(side="left", fill="both", expand=True, padx=(0, 6))
            tk.Frame(tile, bg=accent, height=3).pack(fill="x", pady=(0, 7))
            tk.Label(tile, text=label.upper(), bg=PANEL2, fg=MUTED,
                     font=("Segoe UI", 7, "bold")).pack(anchor="w")
            var = tk.StringVar(value="—")
            self.metric_vars[key] = var
            tk.Label(tile, textvariable=var, bg=PANEL2, fg=INK,
                     font=("Segoe UI", 17, "bold")).pack(anchor="w", pady=(4, 0))

        chart_panel = tk.Frame(right, bg=PANEL, padx=13, pady=12,
                               highlightbackground=BORDER, highlightthickness=1)
        chart_panel.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        chart_head = tk.Frame(chart_panel, bg=PANEL)
        chart_head.pack(fill="x")
        tk.Label(chart_head, text="Search effort", bg=PANEL, fg=INK,
                 font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Label(chart_head, text="LOWER SEARCH EFFORT", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 7, "bold")).pack(side="right")
        self.chart_canvas = tk.Canvas(chart_panel, bg=CANVAS_BG, highlightthickness=0, height=130, bd=0)
        self.chart_canvas.pack(fill="x", expand=False, pady=(8, 0))

        results_panel = tk.Frame(right, bg=PANEL, padx=13, pady=12,
                                 highlightbackground=BORDER, highlightthickness=1)
        results_panel.grid(row=2, column=0, sticky="nsew")
        result_head = tk.Frame(results_panel, bg=PANEL)
        result_head.pack(fill="x")
        tk.Label(result_head, text="Replay & event trace", bg=PANEL, fg=INK,
                 font=("Segoe UI", 12, "bold")).pack(side="left")
        self.replay_status_var = tk.StringVar(value="Ready · Run an attack to create a replay.")
        tk.Label(results_panel, textvariable=self.replay_status_var, bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8), anchor="w", justify="left", wraplength=430).pack(anchor="w", pady=(4, 7))
        replay_bar = tk.Frame(results_panel, bg=PANEL)
        replay_bar.pack(fill="x", pady=(0, 7))
        for label, callback in (("▶ Play", self.play_replay), ("Ⅱ Pause", self.pause_replay),
                                ("↺ Restart", self.restart_replay), ("‹ Step", self.replay_previous),
                                ("Step ›", self.replay_next)):
            tk.Button(replay_bar, text=label, command=callback, bg=PANEL2, fg=TEXT,
                      activebackground=BORDER, relief="flat", bd=0, padx=8, pady=6,
                      font=("Segoe UI", 8, "bold"), cursor="hand2").pack(side="left", padx=(0, 5))
        ttk.Combobox(replay_bar, textvariable=self.replay_speed_var,
                     values=["1200 ms", "750 ms", "350 ms"], state="readonly", width=8).pack(side="right")
        event_head = tk.Frame(results_panel, bg=PANEL)
        event_head.pack(fill="x", pady=(2, 5))
        tk.Label(event_head, text="SECURITY EVENT FEED", bg=PANEL, fg=INK,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.event_count_var = tk.StringVar(value="0 events")
        tk.Label(event_head, textvariable=self.event_count_var, bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8)).pack(side="right")
        self.event_feed = ttk.Treeview(results_panel, columns=("step", "severity", "event", "entity"),
                                       show="headings", height=4)
        for col, title, width in (("step", "STEP", 52), ("severity", "SEVERITY", 75),
                                  ("event", "EVENT", 155), ("entity", "ENTITY", 120)):
            self.event_feed.heading(col, text=title)
            self.event_feed.column(col, width=width, minwidth=45, stretch=(col == "entity"))
        self.event_feed.tag_configure("HIGH", foreground=RED)
        self.event_feed.tag_configure("MEDIUM", foreground=ORANGE)
        self.event_feed.tag_configure("INFO", foreground=BLUE)
        self.event_feed.pack(fill="x", pady=(0, 7))

        self.result_text = tk.Text(results_panel, height=13, wrap="word", bg=OUTPUT_BG,
                                   fg=OUTPUT_TEXT, insertbackground=OUTPUT_TEXT, relief="flat",
                                   font=("Cascadia Code", 9), padx=11, pady=10,
                                   highlightbackground=BORDER, highlightthickness=1, bd=0)
        self.result_text.pack(fill="both", expand=True)
        self.result_text.configure(state="disabled")

        tk.Label(self.ui_content,
                 text="DECOY / NEXUS     ·     EDUCATIONAL SIMULATION ONLY — NO LIVE NETWORK TRAFFIC",
                 bg=BG, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(fill="x", padx=24, pady=(0, 12))

    def _responsive_body_layout(self, event):
        """Stack the dashboard below the graph on narrower windows to avoid clipping."""
        mode = "wide" if event.width >= 1250 else "stacked"
        if mode == self._body_layout_mode:
            return
        self._body_layout_mode = mode
        if mode == "wide":
            self.body = self.graph_panel.master
            self.body.columnconfigure(0, weight=7, uniform="main")
            self.body.columnconfigure(1, weight=5, uniform="main")
            self.graph_panel.grid_configure(row=0, column=0, columnspan=1, sticky="nsew", padx=(0, 12), pady=0)
            self.right_panel.grid_configure(row=0, column=1, columnspan=1, sticky="nsew", pady=0)
        else:
            self.body = self.graph_panel.master
            self.body.columnconfigure(0, weight=1, uniform="main")
            self.body.columnconfigure(1, weight=0, uniform="main")
            self.graph_panel.grid_configure(row=0, column=0, columnspan=2, sticky="nsew", padx=0, pady=(0, 12))
            self.right_panel.grid_configure(row=1, column=0, columnspan=2, sticky="nsew", pady=0)

    def toggle_advanced(self):
        """Show or hide the rarely used configuration and topology tools."""
        if self.advanced_visible:
            self.advanced_panel.pack_forget()
            self.advanced_visible = False
        else:
            self.advanced_panel.pack(fill="x", padx=24, pady=(0, 14), before=self.ui_content.winfo_children()[-2])
            self.advanced_visible = True
        self.root.update_idletasks()

    def _read_budget(self, default=None):
        raw = self.budget_var.get().strip()
        try:
            budget = int(raw)
        except ValueError:
            if default is not None:
                return default
            raise ValueError("Decoy budget must be an integer.")
        if budget < 0 or budget > len(topo.ELIGIBLE_DECOYS):
            raise ValueError(f"Decoy budget must be between 0 and {len(topo.ELIGIBLE_DECOYS)}.")
        return budget

    def _topology_payload(self):
        return {
            "network": topo.NETWORK,
            "positions": {node: list(point) for node, point in topo.POSITIONS.items()},
            "entry_nodes": topo.ENTRY_NODES,
            "real_asset": topo.REAL_ASSET,
            "eligible_decoys": topo.ELIGIBLE_DECOYS,
        }

    @staticmethod
    def _generated_positions(nodes):
        nodes = list(nodes)
        count = len(nodes)
        if count == 1:
            return {nodes[0]: [0.5, 0.5]}
        return {
            node: [0.5 + 0.42 * math.cos(2 * math.pi * i / count),
                   0.5 + 0.42 * math.sin(2 * math.pi * i / count)]
            for i, node in enumerate(nodes)
        }

    def _payload_from_json(self, payload):
        """Parse untrusted imported data into topology arguments without mutating active state."""
        if not isinstance(payload, dict) or not isinstance(payload.get("network"), dict):
            raise ValueError("JSON must contain a 'network' object mapping node names to neighbor lists.")
        raw_network = payload["network"]
        if not raw_network:
            raise ValueError("The network must contain at least one node.")
        network = {}
        for node, neighbors in raw_network.items():
            if not isinstance(node, str) or not node.strip():
                raise ValueError("Every node name must be a non-empty string.")
            if not isinstance(neighbors, list):
                raise ValueError(f"Neighbors for {node!r} must be a JSON list.")
            if any(not isinstance(neighbor, str) or not neighbor.strip() for neighbor in neighbors):
                raise ValueError(f"Every neighbor of {node!r} must be a non-empty string node name.")
            network[node] = list(neighbors)
        nodes = list(network)
        goal = payload.get("real_asset", "RealAsset" if "RealAsset" in network else nodes[-1])
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("real_asset must be a non-empty node name.")
        entries = payload.get("entry_nodes")
        if entries is None:
            entries = [n for n in ("Internet", "GatewayA", "GatewayB") if n in network]
            if not entries:
                entries = [n for n in nodes if n != goal][:1]
        if not isinstance(entries, list) or any(not isinstance(n, str) or not n.strip() for n in entries):
            raise ValueError("entry_nodes must be a list of non-empty node names.")
        raw_positions = payload.get("positions")
        if raw_positions is not None and not isinstance(raw_positions, dict):
            raise ValueError("positions must be an object mapping node names to [x, y] coordinates.")
        generated = self._generated_positions(nodes)
        positions = {node: raw_positions.get(node, generated[node]) if raw_positions else generated[node]
                     for node in nodes}
        eligible = payload.get("eligible_decoys")
        if eligible is None:
            eligible = [n for n in nodes if n not in set(entries) and n != goal]
        if not isinstance(eligible, list) or any(not isinstance(n, str) or not n.strip() for n in eligible):
            raise ValueError("eligible_decoys must be a list of non-empty node names.")
        return network, positions, entries, goal, eligible

    def _commit_topology(self, network, positions, entries, goal, eligible):
        try:
            apply_topology(network, positions, entries, goal, eligible)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            messagebox.showerror("Invalid topology", str(exc) or "The topology data is malformed.")
            return False
        self.decoys.clear()
        self.last_results = []
        self.optimizer_comparison.clear()
        self.last_path = []
        self.pause_replay()
        self.replay_events = []
        self.replay_results = {}
        self.active_replay_event = {}
        self.replay_index = -1
        self._event_rows.clear()
        self._toast_events.clear()
        if hasattr(self, "event_feed"):
            for item in self.event_feed.get_children():
                self.event_feed.delete(item)
            self.event_count_var.set("0 events")
        self.selected_node = None
        self.start_combo.configure(values=topo.ENTRY_NODES)
        self.start_var.set(topo.ENTRY_NODES[0])
        try:
            requested_budget = int(self.budget_var.get().strip())
        except ValueError:
            requested_budget = DECOY_BUDGET
        self.budget_var.set(str(min(max(0, requested_budget), len(topo.ELIGIBLE_DECOYS))))
        self.replay_status_var.set("Replay cleared: topology changed.")
        self._draw_network()
        self._draw_chart([], [])
        self._update_metrics([], "Topology loaded and validated. Existing replay data was cleared.")
        return True

    def import_topology(self):
        path = filedialog.askopenfilename(
            title="Import topology",
            filetypes=[("Topology files", "*.json *.csv"), ("JSON files", "*.json"),
                       ("CSV edge lists", "*.csv"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            if path.lower().endswith(".json"):
                with open(path, "r", encoding="utf-8") as handle:
                    payload = json.load(handle)
                args = self._payload_from_json(payload)
            elif path.lower().endswith(".csv"):
                network = {}
                with open(path, "r", encoding="utf-8-sig", newline="") as handle:
                    reader = csv.DictReader(handle)
                    if not reader.fieldnames:
                        raise ValueError("CSV must have headers 'source,target'.")
                    fields = {name.strip().lower(): name for name in reader.fieldnames}
                    if "source" not in fields or "target" not in fields:
                        raise ValueError("CSV must have headers 'source,target'. Each row represents one undirected edge.")
                    for row in reader:
                        a = (row.get(fields["source"]) or "").strip()
                        b = (row.get(fields["target"]) or "").strip()
                        if not a or not b:
                            continue
                        network.setdefault(a, [])
                        network.setdefault(b, [])
                        if b not in network[a]:
                            network[a].append(b)
                        if a not in network[b]:
                            network[b].append(a)
                if not network:
                    raise ValueError("CSV contains no valid edges.")
                nodes = list(network)
                goal = "RealAsset" if "RealAsset" in network else nodes[-1]
                entries = [n for n in ("Internet", "GatewayA", "GatewayB") if n in network]
                if not entries:
                    entries = [n for n in nodes if n != goal][:1]
                eligible = [n for n in nodes if n not in set(entries) and n != goal]
                args = (network, self._generated_positions(nodes), entries, goal, eligible)
            else:
                raise ValueError("Choose a .json or .csv topology file.")
            self._commit_topology(*args)
        except (OSError, json.JSONDecodeError, csv.Error, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            messagebox.showerror("Import failed", str(exc) or "The selected topology file is malformed.")

    def edit_topology(self):
        window = tk.Toplevel(self.root)
        window.title("Edit Topology JSON")
        window.geometry("760x620")
        window.configure(bg=BG)
        tk.Label(
            window, text="Edit the full topology JSON, then validate and apply it.",
            bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", padx=12, pady=(12, 5))
        editor = tk.Text(window, wrap="none", font=("Consolas", 10), undo=True)
        editor.pack(fill="both", expand=True, padx=12, pady=6)
        editor.insert("1.0", json.dumps(self._topology_payload(), indent=2))
        footer = tk.Frame(window, bg=BG)
        footer.pack(fill="x", padx=12, pady=(4, 12))

        def apply_changes():
            try:
                payload = json.loads(editor.get("1.0", "end"))
                args = self._payload_from_json(payload)
            except (json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
                messagebox.showerror("Invalid topology JSON", str(exc), parent=window)
                return
            if self._commit_topology(*args):
                window.destroy()

        tk.Button(footer, text="Validate & Apply", command=apply_changes,
                  bg=GREEN, fg="white", relief="flat", padx=12, pady=7).pack(side="right")
        tk.Button(footer, text="Cancel", command=window.destroy,
                  bg=PANEL2, fg=INK, relief="flat", padx=12, pady=7).pack(side="right", padx=6)

    def open_topology_builder(self):
        """Open the visual builder. Apply goes through _commit_topology, like JSON import."""
        return TopologyBuilder(self.root, TopologyDraft.from_active(), self._commit_topology)

    def export_topology(self):
        path = filedialog.asksaveasfilename(
            title="Export topology", defaultextension=".json",
            filetypes=[("JSON topology", "*.json")]
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(self._topology_payload(), handle, indent=2)
            messagebox.showinfo("Export complete", f"Topology exported to:\n{path}")
        except OSError as exc:
            messagebox.showerror("Export failed", str(exc))

    def _on_mousewheel(self, event):
        # Scroll the outer page unless the pointer is over a text widget.
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if isinstance(widget, (tk.Text, ttk.Treeview)):
            return
        delta = -1 if event.delta > 0 else 1
        self.scroll_canvas.yview_scroll(delta * 3, "units")

    def pause_replay(self):
        self.replay_playing = False
        if self.replay_after_id is not None:
            try:
                self.root.after_cancel(self.replay_after_id)
            except tk.TclError:
                pass
            self.replay_after_id = None
        if self.replay_events:
            self.replay_status_var.set(f"Paused at step {max(0, self.replay_index) + 1}/{len(self.replay_events)}")

    def play_replay(self):
        if not self.replay_events:
            self.replay_status_var.set("Run an attack first to create replay events.")
            return
        if self.replay_index >= len(self.replay_events) - 1:
            self.replay_index = -1
        self.replay_playing = True
        self._advance_replay()

    def restart_replay(self):
        self.pause_replay()
        if not self.replay_events:
            self.replay_status_var.set("Run an attack first to create replay events.")
            return
        self.replay_index = -1
        self.play_replay()

    def _advance_replay(self):
        if not self.replay_playing or not self.replay_events:
            return
        if self.replay_index < len(self.replay_events) - 1:
            self.replay_index += 1
            self._show_replay_event()
        if self.replay_index >= len(self.replay_events) - 1:
            self.replay_playing = False
            self.replay_after_id = None
            self.replay_status_var.set(f"Replay complete · {len(self.replay_events)} recorded steps")
            return
        try:
            delay = int(self.replay_speed_var.get().split()[0])
        except (ValueError, AttributeError):
            delay = 750
        self.replay_after_id = self.root.after(delay, self._advance_replay)

    def _set_replay(self, result):
        self.pause_replay()
        self.replay_events = list(result.get("events", []))
        self.replay_index = 0 if self.replay_events else -1
        self._show_replay_event()

    def replay_previous(self):
        self.pause_replay()
        if not self.replay_events:
            self.replay_status_var.set("Replay: run an attack first.")
            return
        self.replay_index = max(0, self.replay_index - 1)
        self._show_replay_event()

    def replay_next(self):
        self.pause_replay()
        if not self.replay_events:
            self.replay_status_var.set("Replay: run an attack first.")
            return
        self.replay_index = min(len(self.replay_events) - 1, self.replay_index + 1)
        self._show_replay_event()

    def _show_replay_event(self):
        if not self.replay_events or self.replay_index < 0:
            return
        event = self.replay_events[self.replay_index]
        self.active_replay_event = event
        self.last_path = list(event.get("path_so_far") or [])
        self._draw_network()
        node = event.get("current_node") or "(none)"
        outcome = event.get("outcome") or "in progress"
        self.replay_status_var.set(
            f"Step {self.replay_index + 1}/{len(self.replay_events)} · Node: {node} · {outcome}"
        )
        lines = [
            f"REPLAY STEP {self.replay_index + 1} / {len(self.replay_events)}",
            f"Current node: {node}",
            f"Selected node: {event.get('selected_node') or '(none)'}",
            f"g(n): {event.get('g')}; h(n): {event.get('h')}; f(n): {event.get('f')}",
            f"Path so far: {' → '.join(event.get('path_so_far') or []) or '(none)'}",
            f"Outcome: {outcome}",
            "",
            "Explanation:",
            event.get("explanation", ""),
            "",
            "Evaluated neighbors:",
        ]
        evaluated = event.get("evaluated_nodes") or []
        if evaluated:
            lines.extend(
                f"  {item['node']}: g={item.get('g')}, h={item.get('h')}, f={item.get('f')} — {item.get('status')}"
                for item in evaluated
            )
        else:
            lines.append("  (none)")
        frontier = event.get("frontier") or []
        lines.extend(["", "Frontier, best first (f = h for GBFS, f = g + h for A*):"])
        lines.extend([f"  {item['node']}: g={item['g']}, f={item['f']}" for item in frontier] or ["  (empty)"])
        self._write_results("\n".join(lines))
        self._ingest_replay_events()
        self._refresh_header_status()
        toast_key = (self.replay_index, outcome, node)
        if outcome in ("Real asset compromised", "Captured by decoy") and toast_key not in self._toast_events:
            self._toast_events.add(toast_key)
            if outcome == "Real asset compromised":
                self._toast("HOST COMPROMISED", f"Host: {node}\nStep: {self.replay_index + 1}/{len(self.replay_events)}", "HIGH")
            else:
                self._toast("ATTACKER CAPTURED BY HONEYPOT", f"Decoy: {node}\nStep: {self.replay_index + 1}/{len(self.replay_events)}", "MEDIUM")

    def _compute_node_states(self) -> dict[str, str]:
        """Derive visual states only from recorded replay events and results."""
        states = {}
        for result in getattr(self, "last_results", []):
            path = result.get("path") or []
            outcome = str(result.get("outcome", ""))
            if path:
                for node in path:
                    states.setdefault(node, "UNDER_ATTACK")
                final = path[-1]
                if outcome == "Captured by decoy":
                    states[final] = "CAPTURED"
                elif outcome == "Real asset compromised":
                    states[final] = "COMPROMISED"
                elif "blocked" in outcome.lower():
                    states[final] = "BLOCKED"
        limit = min(getattr(self, "replay_index", -1) + 1, len(getattr(self, "replay_events", [])))
        for event in getattr(self, "replay_events", [])[:max(0, limit)]:
            node = event.get("current_node")
            outcome = str(event.get("outcome", ""))
            if not node:
                continue
            if outcome == "Captured by decoy":
                states[node] = "CAPTURED"
            elif outcome == "Real asset compromised":
                states[node] = "COMPROMISED"
            elif "blocked" in outcome.lower():
                states[node] = "BLOCKED"
            elif "detected" in outcome.lower() and states.get(node) not in ("CAPTURED", "COMPROMISED"):
                states[node] = "DETECTED"
        return states

    def _push_event(self, step, severity, event_type, entity):
        key = (str(step), str(event_type), str(entity))
        if key in self._event_rows:
            return
        self._event_rows.add(key)
        self.event_feed.insert("", 0, values=key[:1] + (severity, event_type, entity), tags=(severity,))
        children = self.event_feed.get_children()
        for child in children[500:]:
            self.event_feed.delete(child)
        while len(self._event_rows) > 500:
            self._event_rows.pop()
        self.event_count_var.set(f"{len(self.event_feed.get_children())} events")

    def _ingest_replay_events(self):
        limit = min(self.replay_index + 1, len(self.replay_events))
        for i, event in enumerate(self.replay_events[:max(0, limit)], 1):
            outcome = str(event.get("outcome", ""))
            entity = event.get("current_node") or "Unknown node"
            if outcome == "Captured by decoy":
                self._push_event(f"step {i}", "INFO", "Attacker captured", entity)
            elif outcome == "Real asset compromised":
                self._push_event(f"step {i}", "HIGH", "Host compromised", entity)
            elif "detected" in outcome.lower():
                self._push_event(f"step {i}", "MEDIUM", "Attacker detected", entity)
            elif outcome and outcome.lower() not in ("in progress", "searching"):
                self._push_event(f"step {i}", "INFO", "Search step", entity)

    def _toast(self, title, body, severity="HIGH", duration=4000):
        color = {"HIGH": RED, "MEDIUM": ORANGE, "INFO": BLUE}.get(severity, BLUE)
        toast = tk.Frame(self.root, bg=PANEL2, highlightbackground=color, highlightthickness=2, padx=14, pady=10)
        toast.place(relx=0.5, y=20, anchor="n")
        tk.Label(toast, text=title, bg=PANEL2, fg=color, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(toast, text=body, bg=PANEL2, fg=TEXT, font=("Segoe UI", 9),
                 wraplength=420, justify="left").pack(anchor="w", pady=(3, 0))
        self.root.after(duration, lambda: toast.destroy() if toast.winfo_exists() else None)

    def _refresh_header_status(self):
        outcomes = [str(r.get("outcome", "")) for r in self.last_results]
        if any("compromised" in o.lower() for o in outcomes):
            count = sum("compromised" in o.lower() for o in outcomes)
            self.header_status_var.set(f"COMPROMISE · {count} EVENT(S)")
        elif any("captured" in o.lower() for o in outcomes):
            count = sum("captured" in o.lower() for o in outcomes)
            self.header_status_var.set(f"CAPTURE · {count} EVENT(S)")
        elif self.replay_events:
            self.header_status_var.set(f"REPLAY · {self.algorithm_var.get()}")
        else:
            self.header_status_var.set(f"IDLE · {len(self.decoys)} DECOYS PLACED")

    def _canvas_positions(self):
        width = max(self.graph_canvas.winfo_width(), 450)
        height = max(self.graph_canvas.winfo_height(), 400)
        margin_x, margin_y = 45, 32
        return {
            node: (margin_x + x * (width - 2 * margin_x),
                   margin_y + y * (height - 2 * margin_y))
            for node, (x, y) in topo.POSITIONS.items()
        }

    def _draw_network(self):
        if not hasattr(self, "graph_canvas"):
            return
        # Undirected link count avoids counting each reciprocal adjacency twice.
        network = topo.NETWORK
        link_count = sum(1 for node, neighbors in network.items()
                         for neighbor in neighbors if node < neighbor)
        eligible = [node for node in topo.ELIGIBLE_DECOYS if node in network]
        if hasattr(self, "topology_stat_vars"):
            self.topology_stat_vars["nodes"].set(str(len(network)))
            self.topology_stat_vars["links"].set(str(link_count))
            self.topology_stat_vars["decoys"].set(f"{len(self.decoys)} / {self._read_budget(default=DECOY_BUDGET)}")
            self.topology_stat_vars["eligible"].set(str(len(eligible)))
        canvas = self.graph_canvas
        canvas.delete("all")
        coords = self._canvas_positions()
        states = self._compute_node_states()
        event = getattr(self, "active_replay_event", {}) or {}
        current_node = event.get("current_node")
        selected_node = event.get("selected_node")
        evaluated = {item.get("node"): item.get("status", "") for item in event.get("evaluated_nodes", [])}
        canvas.create_text(12, 12, anchor="nw", text="TARGET  /  PROTECTED ASSET", fill=INK,
                           font=("Segoe UI", 9, "bold"))
        if event:
            canvas.create_text(12, 30, anchor="nw", text=f"SEARCH STEP {self.replay_index + 1} / {len(self.replay_events)}",
                               fill=BLUE, font=("Segoe UI", 8, "bold"))

        for node, neighbors in topo.NETWORK.items():
            x1, y1 = coords[node]
            for neighbor in neighbors:
                if node < neighbor:
                    x2, y2 = coords[neighbor]
                    color, width = BORDER, 2
                    if self.last_path and node in self.last_path and neighbor in self.last_path:
                        i, j = self.last_path.index(node), self.last_path.index(neighbor)
                        if abs(i - j) == 1:
                            color, width = ORANGE, 4
                    if current_node and {node, neighbor} == {current_node, selected_node}:
                        color, width = BLUE, 5
                    canvas.create_line(x1, y1, x2, y2, fill=color, width=width)

        radius = 23
        for node, (x, y) in coords.items():
            if node == topo.REAL_ASSET:
                fill, outline = "#38242A", RED
            elif node in self.decoys:
                fill, outline = "#392D20", ORANGE
            elif node in topo.ENTRY_NODES:
                fill, outline = "#18333A", BLUE
            else:
                fill, outline = "#252E39", NODE
            state = states.get(node, "NORMAL")
            state_style = NODE_STATE_COLORS[state]
            if state != "NORMAL":
                fill, outline = state_style["fill"], state_style["outline"]
            if node in self.last_path:
                outline = ROUTE
            if node in evaluated:
                status = str(evaluated[node]).lower()
                outline = BLUE if "select" in status or "chosen" in status else NODE
            if node == selected_node:
                outline = BLUE
            if node == current_node:
                outline = GREEN
            canvas.create_oval(x-radius-4, y-radius-4, x+radius+4, y+radius+4,
                               outline=BLUE if node == current_node else CANVAS_BG, width=2)
            canvas.create_oval(x-radius, y-radius, x+radius, y+radius,
                               fill=fill, outline=outline, width=3 if node in (current_node, selected_node) else 2)
            short = node.replace("CustomerRecords", "CustRecords")
            if len(short) > 13:
                short = short[:12] + "…"
            canvas.create_text(x, y, text=short, fill=TEXT, font=("Segoe UI", 7, "bold"),
                               width=radius * 2 + 12)
            if node in self.decoys:
                canvas.create_text(x, y + radius + 9, text="DECOY", fill=ORANGE,
                                   font=("Segoe UI", 7, "bold"))
            if state != "NORMAL":
                canvas.create_text(x + radius - 1, y - radius + 1, text=state_style["badge"],
                                   fill=state_style["outline"], font=("Segoe UI", 10, "bold"))

        if self.last_path:
            # Sit below the "SEARCH STEP" line when a replay step is shown (it occupies y = 30..44).
            route_y = 48 if event else 30
            canvas.create_text(12, route_y, anchor="nw",
                               text="Route: " + " → ".join(self.last_path),
                               fill=ORANGE, font=("Segoe UI", 8),
                               width=max(canvas.winfo_width() - 24, 200))

    def _on_graph_click(self, event):
        for node, (x, y) in self._canvas_positions().items():
            if math.hypot(event.x - x, event.y - y) <= 28:
                if node not in topo.ELIGIBLE_DECOYS:
                    messagebox.showinfo("Node selection", "Only eligible server/workstation nodes can be decoys.")
                    return
                if node in self.decoys:
                    self.decoys.remove(node)
                elif len(self.decoys) >= self._read_budget(default=DECOY_BUDGET):
                    messagebox.showwarning("Decoy budget", f"You can place up to {self._read_budget(default=DECOY_BUDGET)} decoys.")
                    return
                else:
                    self.decoys.add(node)
                self.pause_replay()
                self.last_path = []
                self.replay_events = []
                self.active_replay_event = {}
                self.replay_index = -1
                self.replay_status_var.set("Replay cleared because the decoy placement changed.")
                self._draw_network()
                self._write_results(
                    "Decoy placement updated: " + (", ".join(sorted(self.decoys)) if self.decoys else "none")
                )
                return

    def _write_results(self, text):
        self.result_text.configure(state="normal")
        self.result_text.delete("1.0", "end")
        self.result_text.insert("1.0", text)
        self.result_text.configure(state="disabled")

    def _update_metrics(self, results, status=""):
        total = len(results)
        captures = sum(r["outcome"] == "Captured by decoy" for r in results)
        compromises = sum(r["outcome"] == "Real asset compromised" for r in results)
        explored = sum(r.get("explored", 0) for r in results)
        edges = sum(r.get("cost", 0) for r in results)
        self.metric_vars["capture"].set(f"{100 * captures / total:.0f}%" if total else "—")
        self.metric_vars["compromise"].set(f"{100 * compromises / total:.0f}%" if total else "—")
        self.metric_vars["explored"].set(str(explored) if total else "—")
        self.metric_vars["path"].set(str(edges) if total else "—")
        if status:
            self._write_results(status)
        self._draw_network()

    def run_attack(self):
        algorithm = self.algorithm_var.get()
        start = self.start_var.get()
        model = self._read_model()
        if model is None:
            return
        result = run_search(start, algorithm, self.decoys, model=model)
        self.last_results = [result]
        self.replay_results = {algorithm: result}
        self.last_path = result["path"]
        self._set_replay(result)
        self._update_metrics([result], f"Attack simulation complete: {result['outcome']}.")
        self._draw_chart([result] if algorithm == "GBFS" else [],
                         [result] if algorithm == "A*" else [])
        path_text = " → ".join(result["path"]) if result["path"] else "(no path)"
        self._write_results(
            f"Algorithm: {algorithm}\nStart: {start}\nOutcome: {result['outcome']}\n"
            f"Path: {path_text}\nEdges traversed: {result['cost']}\n"
            f"Nodes explored: {result['explored']}\n"
            f"Active decoys: {', '.join(sorted(self.decoys)) if self.decoys else 'none'}"
        )
        self._show_replay_event()
        self._refresh_header_status()

    def compare_algorithms(self):
        start = self.start_var.get()
        model = self._read_model()
        if model is None:
            return
        gbfs = run_search(start, "GBFS", self.decoys, model=model)
        astar = run_search(start, "A*", self.decoys, model=model)
        self.last_results = [gbfs, astar]
        self.replay_results = {"GBFS": gbfs, "A*": astar}
        self.last_path = gbfs["path"]
        self._set_replay(gbfs)
        self._update_metrics(self.last_results, "Algorithm comparison complete for the selected entry point.")
        self._draw_chart([gbfs], [astar])
        self._refresh_header_status()
        lines = [
            f"Comparison from entry: {start}",
            f"Active decoys: {', '.join(sorted(self.decoys)) if self.decoys else 'none'}",
            "",
        ]
        for result in self.last_results:
            lines.extend([
                f"{result['algorithm']}: {result['outcome']}",
                "  Path: " + (" → ".join(result["path"]) if result["path"] else "(no path)"),
                f"  Edges traversed: {result['cost']}",
                f"  Nodes explored: {result['explored']}",
                "",
            ])
        lines.append("f(n) is the search priority: GBFS uses f = h(n); A* uses f = g(n) + h(n).")
        self._write_results("\n".join(lines))
        self._show_replay_event()

    def optimize_hill_climb(self):
        try:
            seed = int(self.seed_var.get().strip())
            budget = self._read_budget()
            restarts = int(self.restarts_var.get().strip())
            model = self._read_model()
            if model is None:
                return
            placement, evaluation, count = hill_climb_placement(
                budget=budget, restarts=restarts, seed=seed, model=model)
        except (ValueError, TypeError) as exc:
            messagebox.showerror("Invalid optimizer settings", str(exc) or "Enter integer values for seed, budget and restarts.")
            return
        self.decoys = set(placement)
        self.optimizer_comparison["Hill Climbing"] = {
            "placement": list(placement), "score": evaluation["score"],
            "evaluations": count, "capture_rate": evaluation["capture_rate"],
            "compromise_rate": evaluation["compromise_rate"],
        }
        self.last_results = evaluation["results"]
        self.last_path = []
        self.replay_events = []
        self.replay_results = {}
        self.replay_index = -1
        self.replay_status_var.set("Replay cleared: optimizer evaluates placements, not a single attack.")
        self._update_metrics(self.last_results, "Hill Climbing optimization complete. The displayed placement was selected by local search with random restarts.")
        gbfs = [r for r in self.last_results if r["algorithm"] == "GBFS"]
        astar = [r for r in self.last_results if r["algorithm"] == "A*"]
        self._draw_chart(gbfs, astar)
        self._write_results(
            "HILL CLIMBING DEFENDER — Optimize Decoy Placement\n"
            f"Selected decoys: {', '.join(placement)}\n"
            f"Score: {evaluation['score']}\n"
            f"Captured: {evaluation['captures']}/{evaluation['total']} "
            f"({evaluation['capture_rate']:.1f}%)\n"
            f"Compromised: {evaluation['compromises']}/{evaluation['total']} "
            f"({evaluation['compromise_rate']:.1f}%)\n"
            f"Seed: {seed}\nDecoy budget: {budget}\nRandom restarts: {restarts}\nPlacement evaluations: {count}\n"
            f"Attacker model: {describe_model(model)}\n\n"
            + self._optimizer_comparison_text() + "\n"
            "Hill Climbing repeatedly swaps one decoy for an unselected eligible node "
            "and accepts a move only when its score improves. Random restarts help "
            "reduce the chance of getting stuck at a poor local optimum."
        )

    def optimize_exhaustive(self):
        try:
            budget = self._read_budget()
            model = self._read_model()
            if model is None:
                return
            placement, evaluation, count = exhaustive_placement(budget=budget, model=model)
        except (ValueError, TypeError) as exc:
            messagebox.showerror("Invalid optimizer settings", str(exc))
            return
        self.decoys = set(placement)
        self.optimizer_comparison["Exact Baseline"] = {
            "placement": list(placement), "score": evaluation["score"],
            "evaluations": count, "capture_rate": evaluation["capture_rate"],
            "compromise_rate": evaluation["compromise_rate"],
        }
        self.last_results = evaluation["results"]
        self.last_path = []
        self.replay_events = []
        self.replay_results = {}
        self.replay_index = -1
        self.replay_status_var.set("Replay cleared: exact baseline evaluates placements, not a single attack.")
        self._update_metrics(self.last_results, "Exact baseline complete. Every eligible placement combination was evaluated.")
        self._draw_chart(
            [r for r in self.last_results if r["algorithm"] == "GBFS"],
            [r for r in self.last_results if r["algorithm"] == "A*"],
        )
        self._write_results(
            "EXACT BASELINE — Compare with Exact Baseline\n"
            f"Best placement: {', '.join(placement)}\n"
            f"Score: {evaluation['score']}\n"
            f"Captured: {evaluation['captures']}/{evaluation['total']} "
            f"({evaluation['capture_rate']:.1f}%)\n"
            f"Compromised: {evaluation['compromises']}/{evaluation['total']} "
            f"({evaluation['compromise_rate']:.1f}%)\n"
            f"Placements checked: {count}\n"
            f"Attacker model: {describe_model(model)}\n\n"
            + self._optimizer_comparison_text() + "\n"
            "This checks every allowed placement, so it is an exact baseline for "
            "the current graph, budget, and scoring function."
        )

    def _optimizer_comparison_text(self):
        """Render only optimizer runs actually completed in this session."""
        if not self.optimizer_comparison:
            return "OPTIMIZER COMPARISON\nNo optimizer runs recorded yet."
        lines = ["OPTIMIZER COMPARISON (completed runs)",
                 f"{'Method':<18} {'Score':>10} {'Capture':>10} {'Compromise':>12} {'Evaluations':>12}"]
        for name in ("Hill Climbing", "Exact Baseline"):
            result = self.optimizer_comparison.get(name)
            if result is None:
                continue
            lines.append(
                f"{name:<18} {result['score']:>10.2f} "
                f"{result['capture_rate']:>9.1f}% {result['compromise_rate']:>11.1f}% "
                f"{result['evaluations']:>12}"
            )
            lines.append(f"  Placement: {', '.join(result['placement']) or '(none)'}")
        if "Hill Climbing" in self.optimizer_comparison and "Exact Baseline" in self.optimizer_comparison:
            hc = self.optimizer_comparison["Hill Climbing"]
            exact = self.optimizer_comparison["Exact Baseline"]
            lines.append(f"Score gap vs exact baseline: {exact['score'] - hc['score']:.2f}")
        return "\n".join(lines)

    def _read_model(self):
        """Build an AttackerModel from the realism fields; show an error and return None if invalid."""
        try:
            return AttackerModel(
                noise=float(self.noise_var.get().strip()),
                detect_prob=float(self.detect_var.get().strip()),
                lure=float(self.lure_var.get().strip()),
                trials=int(self.trials_var.get().strip()),
                seed=int(self.seed_var.get().strip()),
            ).validate()
        except ValueError as exc:
            messagebox.showerror("Invalid attacker model",
                                 str(exc) or "Noise, detect, lure must be numbers and trials/seed integers.")
            return None

    def run_benchmark_gui(self):
        """Compare all optimisers over several seeds under the current attacker model."""
        model = self._read_model()
        if model is None:
            return
        try:
            budget = self._read_budget()
        except (ValueError, TypeError) as exc:
            messagebox.showerror("Invalid optimizer settings", str(exc))
            return
        self._write_results("Running benchmark… (Hill Climbing & Annealing over 8 seeds)")
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            report = benchmark_report(budget=budget, model=model, seeds=8)
        finally:
            self.root.configure(cursor="")
        self._write_results("OPTIMIZER BENCHMARK\n\n" + report)

    def clear_decoys(self):
        self.decoys.clear()
        self.last_path = []
        self.last_results = []
        self.replay_events = []
        self.replay_results = {}
        self.replay_index = -1
        self.active_replay_event = {}
        self._event_rows.clear()
        if hasattr(self, "event_feed"):
            for item in self.event_feed.get_children():
                self.event_feed.delete(item)
            self.event_count_var.set("0 events")
        self.header_status_var.set(f"IDLE · {len(self.decoys)} DECOYS PLACED")
        self.replay_status_var.set("Replay: decoys cleared; run an attack to record steps.")
        self._draw_network()
        self._update_metrics([], "Decoys cleared.\n\nSelect an entry point and run an attack, compare algorithms, or optimize placement.")
        self._draw_chart([], [])

    def _draw_chart(self, gbfs_results, astar_results):
        canvas = self.chart_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 280)
        height = max(canvas.winfo_height(), 150)
        canvas.create_text(10, 10, anchor="nw", text="Mean nodes explored per result",
                           fill=TEXT, font=("Segoe UI", 9))
        groups = []
        if gbfs_results:
            groups.append(("GBFS", sum(r["explored"] for r in gbfs_results) / len(gbfs_results), BLUE))
        if astar_results:
            groups.append(("A*", sum(r["explored"] for r in astar_results) / len(astar_results), PURPLE))
        if not groups:
            canvas.create_text(width / 2, height / 2, text="Run a comparison to populate chart",
                               fill=TEXT, font=("Segoe UI", 9))
            return

        max_value = max([group[1] for group in groups] + [1])
        top, bottom = 38, height - 28
        chart_height = max(bottom - top, 50)
        bar_width, gap = 62, 35
        total_width = len(groups) * bar_width + (len(groups) - 1) * gap
        start_x = (width - total_width) / 2
        for index, (label, value, color) in enumerate(groups):
            bar_height = (value / max_value) * (chart_height - 22)
            x1 = start_x + index * (bar_width + gap)
            y1 = bottom - bar_height
            canvas.create_rectangle(x1, y1, x1 + bar_width, bottom, fill=color, outline="")
            canvas.create_text(x1 + bar_width / 2, y1 - 9, text=f"{value:.1f}",
                               fill=TEXT, font=("Segoe UI", 9, "bold"))
            canvas.create_text(x1 + bar_width / 2, bottom + 12, text=label,
                               fill=TEXT, font=("Segoe UI", 9))
        canvas.create_line(25, bottom, width - 15, bottom, fill=BORDER)




def launch():
    root = tk.Tk()
    DecoyNexusApp(root)
    root.mainloop()
