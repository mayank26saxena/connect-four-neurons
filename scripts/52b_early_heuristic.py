"""PLAN addendum (w), post-hoc check (added after W3 returned): is the early jump in vertical blocking (11% at step 0, 77% at step 25)
a shortcut? Per checkpoint, on confirmation-split positions (>= 4 stones): how often the greedy legal move is the column of the
opponent's last move, on vertical must-block positions (where that column is the block) and on control positions; plus the
vertical block rate. Writes results/progress_heuristic.json."""
import importlib.util
import json

import numpy as np
import torch

from c4n import config, ns, provenance
from c4n import tactics as T
from c4n.model import load_checkpoint

ROOT = config.ROOT
DEV = "cuda" if torch.cuda.is_available() else "cpu"
spec = importlib.util.spec_from_file_location("vm", ROOT / "scripts" / "40_vertical_map.py")
VM = importlib.util.module_from_spec(spec); spec.loader.exec_module(VM)
BASE = config.load("base")


@torch.no_grad()
def picks(model, moves, g, t, bs=512):
    out = []
    for i in range(0, len(g), bs):
        tok, row, col = T._gather(moves, g[i:i + bs], t[i:i + bs], DEV)
        lg = model(tok)[row, col]
        out.append(lg.argmax(-1).cpu().numpy())
    return np.concatenate(out)


def main():
    mv, sc, ln = ns.load_games("val", VM.K["n_games"])
    sets = VM.block_sets(mv, ln)
    ctrl = T.control_set(mv, ln, sc, VM.K["control_n"], VM.SEED)
    rows = []
    for st in BASE["train"]["ckpt_steps"]:
        m = load_checkpoint(ROOT / BASE["train"]["out_dir"] / f"step_{st:06d}.pt", DEV).eval()
        r = {"step": st}
        for name, s in (("vertical", sets["vertical"]), ("horizontal", sets["horizontal"]), ("control", ctrl)):
            g, t = s["_g"][s["idx"]], s["_t"][s["idx"]]
            p = picks(m, mv, g, t)
            last = mv[g, t - 1]  # column of the move just played (the opponent's, from the mover's side)
            r[f"{name}_plays_last_col"] = float((p == last).mean())
        r["vertical_block"] = T.rate(m, mv, sets["vertical"], DEV)
        rows.append(r)
        print(json.dumps(r), flush=True)
    path = config.results_dir(BASE) / "progress_heuristic.json"
    path.write_text(json.dumps({"posthoc": True, "checkpoints": rows}, indent=1))
    provenance.write(path, {"n_games": VM.K["n_games"]})


if __name__ == "__main__":
    main()
