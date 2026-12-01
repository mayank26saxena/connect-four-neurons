"""PLAN addendum (w), W3: progress measures over the 17 saved checkpoints of the main run (checkpoints/main/step_*.pt).

Per checkpoint, on the confirmation split (val) unless noted:
  behaviour   block rate by threat orientation (the sets of 40_vertical_map.py) and teacher-best agreement on the control set;
  (a) board   mine/theirs/empty probe after layer 3's attention (point 7), refit per checkpoint with the W6 procedure of
              21_world_model.py (analysis games, first 70% fit, rest scored); colour accuracy;
  (b) head    L0H2's attention share on the last mover's earlier moves at the last position of clean vertical pairs (as 40b);
  (c1)/(c2)   share of the vertical push (clean-minus-twin margin gap) removed by patching the final model's 15 directions
              (3 per layer, layers 0-4) / the same SVD refit at that checkpoint on the discovery split;
  (d) alarms  share of the 36 final alarms (results/vertical_map.json) whose direct logit effect promotes their final best
              block column, and their mean pole-signed activation on clean vertical pairs;
  (e)         horizontal D80 (layers 0-4) refit at that checkpoint.
Then normalised curves, 50% / 90% steps and predictions (w-9)-(w-12). Writes results/progress.json. SMOKE=1: 3 checkpoints,
small sets. Run on the GPU host."""
import importlib.util
import json
import os
import time

import numpy as np
import torch

from c4n import circuit as C
from c4n import config, ns, provenance
from c4n import tactics as T
from c4n import worldmodel as WM
from c4n.model import load_checkpoint

ROOT = config.ROOT
SMOKE = bool(os.environ.get("SMOKE"))
DEV = "cuda" if torch.cuda.is_available() else "cpu"


def load_script(name, fname):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / fname)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


VM = load_script("vm", "40_vertical_map.py")      # block_sets, head_attention, K (circuit config, smoke-aware)
WMS = load_script("wms", "21_world_model.py")     # fit_all (W6 probe procedure)
K, SEED = VM.K, VM.SEED
BASE = config.load("base")
STEPS = BASE["train"]["ckpt_steps"]
if SMOKE:
    STEPS = [STEPS[0], STEPS[len(STEPS) // 2], STEPS[-1]]
KDIR = 3
KS = [1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64]
MIN_GAP = 0.1
BOARD_POINT = 7  # residual after layer 3's attention (input to layer 3's MLP)
UP = list(range(5))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def ckpt(step):
    return load_checkpoint(ROOT / BASE["train"]["out_dir"] / f"step_{step:06d}.pt", DEV).eval()


def svd_top(Pt, layers, k):
    out = {}
    for l in layers:
        X = (Pt.acts["clean"][:, l] - Pt.acts["corr"][:, l]).float()
        out[l] = torch.linalg.svd(X, full_matrices=False)[2][:k].contiguous()
    return out


def last_mover_share(model, V):
    att = VM.head_attention(model, V.tok["clean"], V.t, 0, 2).cpu().numpy()
    Pv, s = V.P, []
    for k in range(V.N):
        t = int(Pv["t"][k]); keys = np.arange(1, t)
        same_player = ((keys - 1) % 2) == ((t - 1) % 2)
        s.append(att[k, 1:t][same_player].sum())
    return float(np.mean(s))


def d80(D, target):
    if target <= 0:
        return None
    dirs = svd_top(D, UP, KS[-1])
    for k in KS:
        if D.effect(D.run("clean", subspace={l: dirs[l][:k].T.contiguous() for l in UP}, src="corr")) >= target:
            return 5 * k
    return None


def crossing(steps, y, thr):
    """First step where the normalised curve y reaches thr (linear interpolation); None if never or undefined."""
    ok = [(s, v) for s, v in zip(steps, y) if v is not None]
    if len(ok) < 2:
        return None
    y0, yf = ok[0][1], ok[-1][1]
    if abs(yf - y0) < 1e-9:
        return None
    n = [(s, (v - y0) / (yf - y0)) for s, v in ok]
    for (s0, a), (s1, b) in zip(n, n[1:]):
        if a >= thr:
            return float(s0)
        if b >= thr:
            return float(s0 + (thr - a) / (b - a) * (s1 - s0))
    return None


def interval_at(steps, s):
    for a, b in zip(steps, steps[1:]):
        if a <= s <= b:
            return b - a
    return None


def value_at(steps, y, s):
    ok = [(a, v) for a, v in zip(steps, y) if v is not None]
    for (a, u), (b, v) in zip(ok, ok[1:]):
        if a <= s <= b:
            return u + (v - u) * (s - a) / (b - a) if b > a else u
    return None


def main():
    t0 = time.time()
    torch.manual_seed(SEED)
    data = {sp: ns.load_games(sp, K["n_games"]) for sp in ("analysis", "val")}
    pairs = {}
    for sp, (mv, sc, ln) in data.items():
        P = C.block_pairs(mv, ln, SEED, K["max_pairs"], K["min_stones"])
        pairs[(sp, "vertical")] = C.subset(P, P["orient"] == 0)
        pairs[(sp, "horizontal")] = C.subset(P, P["orient"] == 1)
    mv, sc, ln = data["val"]
    sets = VM.block_sets(mv, ln)
    ctrl = T.control_set(mv, ln, sc, K["control_n"], SEED)
    WC = BASE["worldmodel"]
    ng = 300 if SMOKE else WC["emergence_games"]
    am, _, al = ns.load_games("analysis", ng)
    lab = WM.board_labels(am, al)
    tr = lab["g"] < int(WC["train_frac"] * ng)
    vm_res = json.loads((ROOT / "results" / "vertical_map.json").read_text())
    alarms = vm_res["u3_alarms"]["neurons"]
    log("pairs", {f"{a}/{b}": len(p["t"]) for (a, b), p in pairs.items()}, "alarms", len(alarms), "point", WM.point_names()[BOARD_POINT])

    final = ckpt(STEPS[-1])
    U_final = svd_top(C.Patcher(final, pairs[("analysis", "vertical")], DEV, K["bs"]), UP, KDIR)
    del final

    rows = []
    for st in STEPS:
        m = ckpt(st)
        r = {"step": st}
        with torch.no_grad():
            r["block"] = {o: T.rate(m, mv, s, DEV) for o, s in sets.items()}
            r["agree_control"] = T.rate(m, mv, ctrl, DEV)
        _, pr, _ = WMS.fit_all(m, am, al, lab, tr, [BOARD_POINT], frames=("rel",))
        r["board_colour_acc"] = float(pr[BOARD_POINT]["rel"]["colour_acc"])
        Dv = C.Patcher(m, pairs[("analysis", "vertical")], DEV, K["bs"])
        Vv = C.Patcher(m, pairs[("val", "vertical")], DEV, K["bs"])
        r["l0h2_last_mover"] = last_mover_share(m, Vv)
        r["gap_vertical"] = Vv.gap
        if Vv.gap >= MIN_GAP:
            allN = {l: torch.arange(Vv.Fd, device=DEV) for l in UP}
            r["E_all_vertical"] = Vv.effect(Vv.run("clean", neurons=allN, src="corr"))
            r["c1_final_dirs"] = Vv.effect(Vv.run("clean", subspace={l: U_final[l].T.contiguous() for l in UP}, src="corr"))
            Uc = svd_top(Dv, UP, KDIR)
            r["c2_refit_dirs"] = Vv.effect(Vv.run("clean", subspace={l: Uc[l].T.contiguous() for l in UP}, src="corr"))
        else:
            r["E_all_vertical"] = r["c1_final_dirs"] = r["c2_refit_dirs"] = None
        b5 = m.blocks[5]
        hit, act = [], []
        for a in alarms:
            n, s = a["neuron"], (1.0 if a["pole"] == "+" else -1.0)
            wv = b5.mlp.down.weight[:, n] * m.nf.w
            dla = (m.head.weight @ wv).detach().cpu().numpy(); dla = dla - dla.mean()
            hit.append(int(np.argmax(dla * s)) == a["best_block_col"])
            act.append(float((Vv.acts["clean"][:, 5, n] * s).mean()))
        r["alarm_aligned_share"] = float(np.mean(hit)); r["alarm_mean_act"] = float(np.mean(act))
        del Dv, Vv
        Dh = C.Patcher(m, pairs[("analysis", "horizontal")], DEV, K["bs"])
        r["gap_horizontal"] = Dh.gap
        if Dh.gap >= MIN_GAP:
            e_h = Dh.effect(Dh.run("clean", neurons={l: torch.arange(Dh.Fd, device=DEV) for l in UP}, src="corr"))
            r["d80_horizontal"] = d80(Dh, 0.8 * e_h)
        else:
            r["d80_horizontal"] = None
        del Dh, m
        if DEV == "cuda":
            torch.cuda.empty_cache()
        rows.append(r)
        log(st, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "block"},
            {o: round(v, 3) for o, v in r["block"].items()})

    steps = [r["step"] for r in rows]
    series = {"block_vertical": [r["block"]["vertical"] for r in rows], "block_horizontal": [r["block"]["horizontal"] for r in rows],
              "block_diagonal": [r["block"]["diagonal"] for r in rows], "agree_control": [r["agree_control"] for r in rows],
              "a_board": [r["board_colour_acc"] for r in rows], "b_l0h2": [r["l0h2_last_mover"] for r in rows],
              "c1_final_dirs": [r["c1_final_dirs"] for r in rows], "c2_refit_dirs": [r["c2_refit_dirs"] for r in rows],
              "d_alarm_aligned": [r["alarm_aligned_share"] for r in rows], "d_alarm_act": [r["alarm_mean_act"] for r in rows]}
    cross = {k: {"50": crossing(steps, y, 0.5), "90": crossing(steps, y, 0.9)} for k, y in series.items()}
    bv50 = cross["block_vertical"]["50"]
    iv = interval_at(steps, bv50) if bv50 is not None else None

    def before(a):  # strictly earlier than vertical blocking's 50% step by more than one checkpoint interval there
        return bool(a is not None and bv50 is not None and iv is not None and a < bv50 - iv)
    pred = {
        "w9": before(cross["a_board"]["90"]),
        "w10": bool(cross["b_l0h2"]["50"] is not None and bv50 is not None and cross["b_l0h2"]["50"] <= bv50),
        "w11": bool(not before(cross["d_alarm_aligned"]["90"])),
    }
    c1_at, c2_at = (value_at(steps, series["c1_final_dirs"], bv50), value_at(steps, series["c2_refit_dirs"], bv50)) if bv50 is not None else (None, None)
    pred["w12"] = bool(c2_at is not None and c1_at is not None and c2_at >= 0.5 and c1_at < 0.5)
    out = {"smoke": SMOKE, "steps": steps, "checkpoints": rows, "series": series, "crossings": cross,
           "block_vertical_50": bv50, "interval_at_bv50": iv, "c1_at_bv50": c1_at, "c2_at_bv50": c2_at,
           "predictions_hold": pred, "min_gap": MIN_GAP, "seconds": round(time.time() - t0, 1)}
    path = config.results_dir(BASE) / ("progress_smoke.json" if SMOKE else "progress.json")
    path.write_text(json.dumps(out, indent=1))
    provenance.write(path, {**K, "steps": steps, "kdir": KDIR, "ks": KS, "board_point": BOARD_POINT, "min_gap": MIN_GAP})
    log("crossings", cross, "predictions", pred, f"wrote {path} in {out['seconds']}s")


if __name__ == "__main__":
    main()
