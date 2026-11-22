"""TopologyBuilder: the minimal modal window that edits a TopologyDraft with the mouse."""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import messagebox, simpledialog

from theme import BG, CANVAS_BG, GREEN, INK, MUTED, PANEL, PANEL2, TEXT
from topology_draft import TopologyDraft


class TopologyBuilder:
    """
    Minimal modal editor for a TopologyDraft.

      Add node mode  : click empty space to create a node (you are asked for its name);
                       click an existing node to select it.
      Connect mode   : click one node, then another, to toggle the link between them.
      Remove         : right-click a node, press Delete, or use the button.

    "Apply" hands the result to `on_apply` (DecoyNexusApp._commit_topology), so
    validation and state reset are identical to JSON import.
    """

    RADIUS = 22
    MARGIN_X, MARGIN_Y = 45, 32

    def __init__(self, parent, draft: TopologyDraft, on_apply):
        self.draft = draft
        self.on_apply = on_apply
        self.selected: str | None = None
        self.window = tk.Toplevel(parent)
        self.window.title("Topology Builder")
        self.window.geometry("1000x640")
        self.window.minsize(760, 520)
        self.window.configure(bg=BG)
        self.mode = tk.StringVar(value="add")
        self.status_var = tk.StringVar()
        self._build()
        try:
            self.window.transient(parent)
            self.window.wait_visibility()
            self.window.grab_set()
        except tk.TclError:
            pass
        self._redraw()

    # ---- layout -------------------------------------------------------------
    def _build(self):
        win = self.window
        tk.Label(win, text="TOPOLOGY BUILDER", bg=BG, fg=INK,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(win, text="Add node: click empty space.   Connect: click two nodes.   "
                           "Right-click or Delete removes a node.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=14, pady=(0, 8))
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=14)
        self.canvas = tk.Canvas(body, bg=CANVAS_BG, highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        side = tk.Frame(body, bg=PANEL, padx=12, pady=12,
                        highlightbackground="#2b3b52", highlightthickness=1)
        side.pack(side="right", fill="y", padx=(10, 0))
        tk.Label(side, text="MODE", bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        for text, value in (("Add node", "add"), ("Connect nodes", "connect")):
            tk.Radiobutton(side, text=text, value=value, variable=self.mode,
                           command=self._mode_changed, bg=PANEL, fg=TEXT, selectcolor=PANEL2,
                           activebackground=PANEL, activeforeground=TEXT, anchor="w").pack(fill="x")
        tk.Label(side, text="SELECTED NODE", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(12, 0))

        def button(text, command, bg=PANEL2, fg=TEXT):
            tk.Button(side, text=text, command=command, bg=bg, fg=fg, relief="flat",
                      padx=8, pady=6, anchor="w").pack(fill="x", pady=2)

        button("Toggle entry point", self.toggle_entry_selected)
        button("Set as real asset", self.set_asset_selected)
        button("Remove selected", self.remove_selected)
        tk.Label(side, text="WHOLE DRAFT", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(12, 0))
        button("Reload current network", self.reload_current)
        button("Clear all", self.clear_all)
        tk.Label(side, textvariable=self.status_var, bg=PANEL, fg=MUTED, justify="left",
                 wraplength=210, font=("Segoe UI", 8)).pack(anchor="w", pady=(14, 0))
        footer = tk.Frame(win, bg=BG)
        footer.pack(fill="x", padx=14, pady=10)
        tk.Button(footer, text="Validate & Apply", command=self.apply, bg=GREEN, fg="white",
                  relief="flat", padx=12, pady=7).pack(side="right")
        tk.Button(footer, text="Cancel", command=self.window.destroy, bg=PANEL2, fg=INK,
                  relief="flat", padx=12, pady=7).pack(side="right", padx=6)
        self.canvas.bind("<Button-1>", self._on_left_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Configure>", lambda _e: self._redraw())
        self.window.bind("<Delete>", lambda _e: self.remove_selected())

    # ---- geometry -----------------------------------------------------------
    def _size(self):
        return max(self.canvas.winfo_width(), 450), max(self.canvas.winfo_height(), 400)

    def _coords(self) -> dict[str, tuple[float, float]]:
        w, h = self._size()
        return {node: (self.MARGIN_X + x * (w - 2 * self.MARGIN_X),
                       self.MARGIN_Y + y * (h - 2 * self.MARGIN_Y))
                for node, (x, y) in self.draft.positions.items()}

    def _node_at(self, event) -> str | None:
        for node, (x, y) in self._coords().items():
            if math.hypot(event.x - x, event.y - y) <= self.RADIUS + 6:
                return node
        return None

    # ---- events -------------------------------------------------------------
    def _mode_changed(self):
        self.selected = None
        self._redraw()

    def _on_left_click(self, event):
        node = self._node_at(event)
        if self.mode.get() == "add":
            if node is not None:
                self.selected = node
            else:
                self._add_node_at(event)
        elif node is None or node == self.selected:
            self.selected = None
        elif self.selected is None:
            self.selected = node
        else:
            self._guard(lambda: self.draft.toggle_edge(self.selected, node))
            self.selected = None
        self._redraw()

    def _on_right_click(self, event):
        node = self._node_at(event)
        if node is not None:
            self.selected = node
            self.remove_selected()

    def _add_node_at(self, event):
        w, h = self._size()
        x = min(max((event.x - self.MARGIN_X) / (w - 2 * self.MARGIN_X), 0.0), 1.0)
        y = min(max((event.y - self.MARGIN_Y) / (h - 2 * self.MARGIN_Y), 0.0), 1.0)
        name = simpledialog.askstring("New node", "Node name:", parent=self.window,
                                      initialvalue=self.draft.next_default_name())
        if name is None:
            return
        self._guard(lambda: self.draft.add_node(name, x, y))

    def _guard(self, action) -> bool:
        try:
            action()
            return True
        except ValueError as exc:
            messagebox.showerror("Topology Builder", str(exc), parent=self.window)
            return False

    def _need_selection(self) -> bool:
        if self.selected is None:
            messagebox.showinfo("Topology Builder", "Select a node first (Add mode: click it).",
                                parent=self.window)
            return False
        return True

    # ---- commands -----------------------------------------------------------
    def toggle_entry_selected(self):
        if self._need_selection():
            self._guard(lambda: self.draft.toggle_entry(self.selected))
            self._redraw()

    def set_asset_selected(self):
        if self._need_selection():
            self._guard(lambda: self.draft.set_asset(self.selected))
            self._redraw()

    def remove_selected(self):
        if self.selected is not None and self.selected in self.draft.positions:
            self.draft.remove_node(self.selected)
        self.selected = None
        self._redraw()

    def reload_current(self):
        self.draft = TopologyDraft.from_active()
        self.selected = None
        self._redraw()

    def clear_all(self):
        self.draft.clear()
        self.selected = None
        self._redraw()

    def apply(self):
        try:
            args = self.draft.to_topology()
        except ValueError as exc:
            messagebox.showerror("Cannot apply", str(exc), parent=self.window)
            return
        problems = self.draft.warnings()
        if problems and not messagebox.askyesno(
                "Apply anyway?", "\n".join(problems) + "\n\nApply this topology anyway?",
                parent=self.window):
            return
        if self.on_apply(*args):          # DecoyNexusApp._commit_topology: validates and resets the app
            self.window.destroy()

    # ---- drawing ------------------------------------------------------------
    def _redraw(self):
        canvas = self.canvas
        canvas.delete("all")
        coords = self._coords()
        for edge in self.draft.edges:
            a, b = tuple(edge)
            canvas.create_line(*coords[a], *coords[b], fill="#40546a", width=2)
        r = self.RADIUS
        for node, (x, y) in coords.items():
            if node == self.draft.asset:
                fill, outline, tag = "#5c2832", "#f07c7c", "ASSET"
            elif node in self.draft.entries:
                fill, outline, tag = "#244e68", "#7cc8e2", "ENTRY"
            else:
                fill, outline, tag = "#23384b", "#91a3b7", ""
            width = 2
            if node == self.selected:
                outline, width = "#ffffff", 4
            canvas.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=outline, width=width)
            label = node if len(node) <= 11 else node[:10] + "…"
            canvas.create_text(x, y, text=label, fill="#f5f2eb", font=("Segoe UI", 7, "bold"))
            if tag:
                canvas.create_text(x, y + r + 9, text=tag, fill=outline, font=("Segoe UI", 7, "bold"))
        if not coords:
            w, h = self._size()
            canvas.create_text(w / 2, h / 2, text="Empty canvas — click to add your first node",
                               fill=MUTED, font=("Segoe UI", 10))
        text = (f"{len(self.draft.positions)} nodes · {len(self.draft.edges)} links\n"
                f"Entries: {', '.join(self.draft.entries) or '—'}\n"
                f"Asset: {self.draft.asset or '—'}\n"
                f"Selected: {self.selected or '—'}")
        problems = self.draft.warnings()
        if problems:
            text += "\n\n⚠ " + "\n⚠ ".join(problems)
        self.status_var.set(text)
