"""PLAN addendum (x), X2: the three switches of (u-5) by resample ablation instead of mean ablation.

At every position, the component (gathering head output; the 15 directions, 3 per layer of layers 0-4; the column alarms R)
takes its value at the same position of a different, randomly chosen analysis game that is long enough. Same position sets as
(u-5); random controls of the same size (random 3-dim subspaces per layer; random last-layer neurons outside the circuit),
20 draws. Mean ablation is rerun alongside for the side-by-side table. Writes results/resample_switches.json. Main model only.
SMOKE=1: wiring check. Run on the GPU host."""
import importlib.util
import json
import os
import time

import numpy as np
import torch

from c4n import circuit as C
from c4n import config, ns, provenance
from c4n import tactics as T
from c4n.model import tokens_from_moves

ROOT = config.ROOT
CFG = config.load("circuit")
SMOKE = bool(os.environ.get("SMOKE"))
K = {**CFG, **(CFG["smoke"] if SMOKE else {})}
DEV = "cuda" if torch.cuda.is_available() else "cpu"
SEED = K["seed"]
N_RAND = 3 if SMOKE else 20
KDIR = 3
OUT = config.results_dir(CFG) / ("resample_switches_smoke.json" if SMOKE else "resample_switches.json")

spec = importlib.util.spec_from_file_location("vm", ROOT / "scripts" / "40_vertical_map.py")
VM = importlib.util.module_from_spec(spec); spec.loader.exec_module(VM)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


@torch.no_grad()
def rate_resample(model, moves, gt, src, comp, seed, bs=512):
    """Like tactics.rate, with `comp` resampled from source games. comp = {"head": (l, h)} | {"dirs": {l: (k, F)}} |
    {"neurons": {l: LongTensor}}. One source game per target game, drawn with a fixed seed among games long enough."""
    s_moves, s_len = src
    rng = np.random.default_rng(seed)
    hits, n = 0, len(gt["idx"])
    for i in range(0, n, bs):
        sl = slice(i, i + bs)
        gid, tpos = gt["_g"][gt["idx"][sl]], gt["_t"][gt["idx"][sl]]
        ug, inv = np.unique(gid, return_inverse=True)
        need = np.zeros(len(ug), dtype=np.int64)
        np.maximum.at(need, inv, tpos)
        pick = np.array([rng.choice(np.flatnonzero(s_len > m)) for m in need])
        tok = tokens_from_moves(torch.as_tensor(moves[ug])).to(DEV)
        stok = tokens_from_moves(torch.as_tensor(s_moves[pick])).to(DEV)
        rec_a, rec_y = {}, {}

        def rhook(l, a, g, u):
            rec_a[l] = a; return a

        def ryhook(l, y):
            rec_y[l] = y; return y
        model(stok, hook=rhook, attn_hook=ryhook)
        hook = ahook = None
        if "head" in comp:
            hl, hh = comp["head"]

            def ahook(l, y):
                if l != hl:
                    return y
                y = y.clone(); y[:, hh] = rec_y[l][:, hh]; return y
        if "dirs" in comp:
            U = comp["dirs"]

            def hook(l, a, g, u):
                if l not in U:
                    return a
                Pm = U[l]
                return a + ((rec_a[l] - a) @ Pm.T) @ Pm
        if "neurons" in comp:
            ix = comp["neurons"]

            def hook(l, a, g, u):
                if l not in ix:
                    return a
                a = a.clone(); a[..., ix[l]] = rec_a[l][..., ix[l]]; return a
        lg = model(tok, hook=hook, attn_hook=ahook)[torch.as_tensor(inv, device=DEV), torch.as_tensor(tpos, device=DEV)]
        legal = torch.as_tensor(gt["legal"][sl], device=DEV)
        good = torch.as_tensor(gt["good"][sl], device=DEV)
        p = lg.masked_fill(~legal, -1e9).argmax(-1)
        hits += good.gather(1, p[:, None]).sum().item()
    return hits / max(1, n)


def main():
    t0 = time.time()
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    model = ns.load_model(DEV)
    Fd = model.cfg["d_ff"]
    vm = json.loads((config.results_dir(CFG) / "vertical_map.json").read_text())
    Vc = [n["id"] for n in vm["circuit"]["neurons"]]
    R = [f for f in Vc if f // Fd == 5]
    head = tuple(vm.get("gathering_head", {}).get("head", VM.HEAD))
    an = ns.load_games("analysis", K["n_games"])
    mv, sc, ln = ns.load_games("val", K["n_games"])
    P = C.block_pairs(an[0], an[2], SEED, K["max_pairs"], K["min_stones"])
    D = C.Patcher(model, C.subset(P, P["orient"] == 0), DEV, K["bs"])
    U = {}
    for l in range(5):
        X = (D.acts["clean"][:, l] - D.acts["corr"][:, l]).float()
        U[l] = torch.linalg.svd(X, full_matrices=False)[2][:KDIR].contiguous()
    del D
    sets = VM.block_sets(mv, ln)
    ctrl = T.control_set(mv, ln, sc, K["control_n"], SEED)
    src = (an[0], an[2])
    mean_a, mean_y = T.means(model, an[0], an[2], DEV)
    mu = {l: mean_a[l].to(DEV) @ U[l].T for l in U}

    def all_sets(fn):
        r = {o: fn(s) for o, s in sets.items()}
        r["control"] = fn(ctrl)
        return r
    comps = {"head": {"head": head}, "directions": {"dirs": U}, "readout": {"neurons": C.by_layer(R, Fd, DEV)}}
    mean_hooks = {"head": dict(attn_hook=T.head_mean_hook(*head, mean_y)), "directions": dict(hook=VM.dir_hook(U, mu)),
                  "readout": dict(hook=VM.neuron_mean_hook(R, mean_a, Fd))}
    res = {"smoke": SMOKE, "head": list(head), "n_alarms": len(R),
           "n_positions": {o: int(len(s["idx"])) for o, s in sets.items()} | {"control": int(len(ctrl["idx"]))}}
    res["none"] = all_sets(lambda s: T.rate(model, mv, s, DEV))
    res["resample"] = {k: all_sets(lambda s, c=c: rate_resample(model, mv, s, src, c, SEED)) for k, c in comps.items()}
    res["mean"] = {k: all_sets(lambda s, h=h: T.rate(model, mv, s, DEV, **h)) for k, h in mean_hooks.items()}
    log("resample", res["resample"], "mean", res["mean"])
    pool = np.setdiff1d(np.arange(5 * Fd, 6 * Fd), np.array(Vc))
    rr, rd = [], []
    for j in range(N_RAND):
        ids = list(rng.choice(pool, len(R), replace=False))
        rr.append(all_sets(lambda s: rate_resample(model, mv, s, src, {"neurons": C.by_layer(ids, Fd, DEV)}, SEED + 1 + j)))
        Ur = {l: torch.linalg.qr(torch.as_tensor(rng.standard_normal((Fd, KDIR)), dtype=torch.float32, device=DEV))[0].T.contiguous() for l in range(5)}
        rd.append(all_sets(lambda s: rate_resample(model, mv, s, src, {"dirs": Ur}, SEED + 1 + j)))
    med = lambda rs, k: float(np.median([r[k] for r in rs]))
    res["random_readout_median"] = {k: med(rr, k) for k in res["none"]}
    res["random_directions_median"] = {k: med(rd, k) for k in res["none"]}
    base = res["none"]
    drop = lambda kind, comp, k: base[k] - res[kind][comp][k]
    res["predictions_hold"] = {"x6": bool(drop("resample", "readout", "vertical") >= 0.15
                                          and base["vertical"] - res["random_readout_median"]["vertical"] <= 0.02
                                          and drop("resample", "readout", "control") < drop("mean", "readout", "control"))}
    res["seconds"] = round(time.time() - t0, 1)
    OUT.write_text(json.dumps(res, indent=1))
    provenance.write(OUT, {**K, "head": list(head), "k_dir": KDIR, "n_random": N_RAND})
    log("x6", res["predictions_hold"], f"wrote {OUT} in {res['seconds']}s")


if __name__ == "__main__":
    main()
