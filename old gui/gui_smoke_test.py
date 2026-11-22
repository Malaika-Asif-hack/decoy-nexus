"""Scripted GUI check on a (virtual) display:  xvfb-run python gui_smoke_test.py"""
import sys, itertools
import os, tkinter as tk
from tkinter import messagebox, simpledialog
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui
import topology as topo

dialogs = []
for name in ("showerror", "showinfo", "showwarning"):
    setattr(messagebox, name, lambda *a, _n=name, **k: dialogs.append((_n, a[1] if len(a) > 1 else "")))
messagebox.askyesno = lambda *a, **k: (dialogs.append(("askyesno", a[1])), True)[1]
names = itertools.cycle(["Net", "Gate", "HostA", "HostB", "Crown"])
simpledialog.askstring = lambda *a, **k: next(names)

root = tk.Tk(); root.geometry("1360x900"); app = gui.DecoyNexusApp(root); root.update()
fails = []
def check(label, cond):
    print(("ok   " if cond else "FAIL ") + label)
    if not cond: fails.append(label)

# ---- defensive import parsing and replay cancellation
try:
    app._payload_from_json({"network": {"Entry": [["Asset"]], "Asset": ["Entry"]}})
    malformed_import_rejected = False
except (ValueError, TypeError, KeyError, AttributeError, IndexError):
    malformed_import_rejected = True
check("malformed JSON neighbor values rejected without mutating topology", malformed_import_rejected)
app.run_attack(); app.play_replay(); app.pause_replay(); root.update()
check("replay can be interrupted without a pending playback callback", not app.replay_playing and app.replay_after_id is None)

# ---- full-app smoke on the default network (all earlier buttons + new frontier text)
app.run_attack(); app.compare_algorithms(); [app.replay_next() for _ in range(3)]
txt = app.result_text.get("1.0", "end")
check("replay panel prints the frontier labelled with f (f = h for GBFS, g + h for A*)",
      "Frontier, best first (f = h for GBFS, f = g + h for A*)" in txt and "REPLAY STEP" in txt)
def header_overlaps():
    cv = app.graph_canvas
    items = [(cv.itemcget(i, "text"), cv.bbox(i)) for i in cv.find_all()
             if cv.type(i) == "text" and cv.coords(i)[0] == 12]
    return [(a[0][:18], b[0][:18]) for k, a in enumerate(items) for b in items[k + 1:]
            if a[1][1] < b[1][3] and b[1][1] < a[1][3]]
root.update()
check("canvas header lines (target / step / route) do not overlap during replay", header_overlaps() == [])
app.optimize_hill_climb(); app.optimize_exhaustive(); app.run_benchmark_gui(); root.update()
comparison_text = app._optimizer_comparison_text()
check("optimizer comparison records completed methods side by side", "Hill Climbing" in comparison_text and "Exact Baseline" in comparison_text and "Score gap vs exact baseline" in comparison_text)

# ---- builder: build a network purely with simulated mouse events
b = app.open_topology_builder(); b.window.update()
check("builder opens with current network loaded", len(b.draft.positions) == len(topo.NETWORK))
b.clear_all()
cv = b.canvas
def click(x, y, button=1):
    cv.event_generate(f"<Button-{button}>", x=int(x), y=int(y)); b.window.update()
W, H = b._size()
for px, py in ((0.05, 0.5), (0.3, 0.5), (0.6, 0.2), (0.6, 0.8), (0.95, 0.5)):
    click(45 + px * (W - 90), 32 + py * (H - 64))
check("5 nodes added by clicking empty space", sorted(b.draft.positions) == sorted(["Net","Gate","HostA","HostB","Crown"]))
co = b._coords()
b.mode.set("connect")
for a, c in (("Net","Gate"),("Gate","HostA"),("Gate","HostB"),("HostA","Crown"),("HostB","Crown")):
    click(*co[a]); click(*co[c])
check("5 links created by click-click", len(b.draft.edges) == 5)
b.mode.set("add"); click(*co["Net"]); b.toggle_entry_selected()
click(*co["Crown"]); b.set_asset_selected()
check("entry/asset marked", b.draft.entries == ["Net"] and b.draft.asset == "Crown")
b.window.update()
# right-click removal on a throw-away node, then undo by re-adding is unnecessary: test on a copy
click(*co["HostB"], button=3)
check("right-click removes node + its links", "HostB" not in b.draft.positions and len(b.draft.edges) == 3)
dialogs.clear()
click(45 + 0.6 * (W - 90), 32 + 0.8 * (H - 64))   # re-add a node; the name cycle returns 'Net' (duplicate)
# name cycle returned 'Net' (duplicate) -> expect an error dialog, not a crash
check("duplicate name rejected with a dialog", any("already exists" in str(d[1]) for d in dialogs))
cv.update(); root.update()
b.apply()
check("apply committed through _commit_topology", topo.REAL_ASSET == "Crown" and topo.ENTRY_NODES == ["Net"]
      and sorted(topo.ELIGIBLE_DECOYS) == ["Gate", "HostA"])
check("start combo updated by existing commit logic", list(app.start_combo.cget("values")) == ["Net"])
app.run_attack(); app.compare_algorithms(); app.optimize_hill_climb(); root.update()
check("app keeps working on the built topology", True)

# ---- invalid apply: no asset
b2 = app.open_topology_builder(); b2.draft.set_asset("Crown"); b2.draft.asset = None; dialogs.clear(); b2.apply()
check("apply without asset shows error and keeps window", any(d[0] == "showerror" for d in dialogs) and b2.window.winfo_exists())
b2.window.destroy()
# ---- warning path: entry with no route -> askyesno shown
b3 = app.open_topology_builder(); b3.draft.add_node("Orphan", .5, .9); b3.draft.toggle_entry("Orphan"); dialogs.clear(); b3.apply()
check("unreachable-entry warning asked before applying", any(d[0] == "askyesno" for d in dialogs))
app.run_attack(); root.update()
print("RESULT:", "FAILED " + str(fails) if fails else "all GUI checks passed")
root.destroy()
