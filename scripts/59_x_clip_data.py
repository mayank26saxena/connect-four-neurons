"""Numbers for the X clip (x-clip/connect4.html): vertical-block and ordinary-play rates with each part switched off.
Reads results/vertical_map.json (study u, mean ablation, held-out games) and writes x-clip/data.js. Run: uv run python scripts/59_x_clip_data.py"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
u = json.loads((ROOT / "results/vertical_map.json").read_text())["u5_switches"]
A, N = u["accuracy"], u["n_positions"]
steps = [("Intact model", "none"), ("Head off", "head"), ("Directions off", "directions"), ("Alarms off", "readout")]
out = {"steps": [{"label": l, "part": k, "vertical": A[k]["vertical"], "other": A[k]["control"]} for l, k in steps],
       "n_vertical": N["vertical"], "n_other": N["control"], "source": "results/vertical_map.json u5_switches"}
# the post states these rounded values; fail if the results file disagrees
want = {"none": (100, 95), "head": (73, 90), "directions": (64, 84), "readout": (70, 80)}
for s in out["steps"]:
    got = (round(100 * s["vertical"]), round(100 * s["other"]))
    assert got == want[s["part"]], (s["part"], got, want[s["part"]])
(ROOT / "x-clip/data.js").write_text("window.CLIP_DATA = " + json.dumps(out, indent=1) + ";\n")
print("wrote x-clip/data.js:", [(s["part"], round(100 * s["vertical"]), round(100 * s["other"])) for s in out["steps"]])
