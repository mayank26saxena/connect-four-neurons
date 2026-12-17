"""PLAN addendum (x), X1: how many units of each basis carry 80% of the push towards a block (layers 0-4, per orientation).

Bases: neurons (identity), two random rotations, PCA of activations, a TopK sparse autoencoder per layer, and the contrast SVD
directions with a greedy (step-of-one) allocation. Every basis uses the (s)/(t) rule: attribution ranking from per-pair
gradients, exact single-unit patching of the top 1,000, order by exact effect, grow the set until it removes 80% of what all
of layers 0-4 carry. A patch is a replacement at the last position, computed from the current (already patched) activation a:
for an orthonormal basis and unit set S, a' = a + (a_twin - a) Q_S Q_S^T; for the autoencoder,
a' = a + (z(a_twin) - z(a))[S] W_dec[S] (the reconstruction error stays). The first (x) run added the recorded clean-to-twin
difference instead, which overshoots when several layers are patched; that version is kept in bases_additive.json.
Chosen on the discovery split (analysis), reported on the confirmation split (val) with game-bootstrap intervals.

Env: BASES (comma list from neurons,rot,pca,sae,dirs; default all), C4N_MODEL / C4N_RESULTS (other models), SMOKE=1 (wiring
check). Writes <results_dir>/bases.json. Run on the GPU host."""
import json
import os
import time

import numpy as np
import torch

from c4n import circuit as C
from c4n import config, ns, provenance
from c4n.model import tokens_from_moves

CFG = config.load("circuit")
SMOKE = bool(os.environ.get("SMOKE"))
K = {**CFG, **(CFG["smoke"] if SMOKE else {})}
DEV = "cuda" if torch.cuda.is_available() else "cpu"
SEED = K["seed"]
BASES = os.environ.get("BASES", "neurons,rot,pca,sae,dirs").split(",")
OUT = config.results_dir(CFG) / ("bases_smoke.json" if SMOKE else "bases.json")
LAYERS = list(range(5))
ORS = C.ORIENT[:3]
N_EXACT = 40 if SMOKE else 1000
MAX_PER = 200 if SMOKE else 4000
N_BOOT = 50 if SMOKE else 1000
ROT_SEEDS = (1, 2)
PCA_GAMES = 200 if SMOKE else 2000
SAE = {"latents_mult": 4, "k": 32, "games": 500 if SMOKE else 20000, "steps": 300 if SMOKE else 8000, "batch": 2048, "lr": 4e-4,
       "aux_k": 256, "aux_coef": 1 / 32, "dead_after": 2_000_000, "heldout_positions": 5000 if SMOKE else 100_000}
ADEQ = {"fvu": 0.15, "dead": 0.10}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def neuron_ks(n_total):
    ks = list(range(1, 101)) + list(range(110, 1001, 10)) + list(range(1100, n_total + 1, 100))
    return sorted({k for k in ks if k <= n_total} | {n_total})


def per_pair_grads(P):
    """d margin / d a at the last position of the clean run, per pair: {layer: (N, F)}."""
    G = {l: torch.zeros(P.N, P.Fd, device=P.dev) for l in LAYERS}
    for sl, tt, ar in P._batches():
        store = {}

        def hook(l, a, g, u):
            if l in G:
                a.retain_grad(); store[l] = a
            return a
        with torch.enable_grad():
            lg = P.m(P.tok["clean"][sl], hook=hook)[ar, tt]
            C.margin(lg, P.good[sl], P.legal[sl]).sum().backward()
        for l, a in store.items():
            G[l][sl] = a.grad[ar, tt]
        P.m.zero_grad(set_to_none=True)
    return G


@torch.no_grad()
def run_rep(P, basis, units):
    """Margins (N,) of the clean run with the units {layer: LongTensor} of `basis` replaced by the twin run's, at the last
    position, from the current activation."""
    out = []
    for sl, tt, ar in P._batches():
        def hook(l, a, g, u, sl=sl, tt=tt, ar=ar):
            if l not in units:
                return a
            a = a.clone(); a[ar, tt] = basis.patch(l, a[ar, tt], P.acts["corr"][sl, l], units[l])
            return a
        lg = P.m(P.tok["clean"][sl], hook=hook)[ar, tt]
        out.append(C.margin(lg, P.good[sl], P.legal[sl]))
    return torch.cat(out).cpu().numpy()


class Ortho:
    """An orthonormal basis per layer: Q[l] (F, F), columns = units."""
    def __init__(self, Q):
        self.Q = Q

    def coeffs(self, P):  # per-pair change of each unit's coordinate, twin minus clean: {l: (N, F)}
        return {l: (P.acts["corr"][:, l] - P.acts["clean"][:, l]) @ self.Q[l] for l in LAYERS}

    def patch(self, l, cur, twin, ix):
        q = self.Q[l][:, ix]
        return cur + ((twin - cur) @ q) @ q.T

    def grad_proj(self, G):
        return {l: G[l] @ self.Q[l] for l in LAYERS}


class Dict:
    """Sparse autoencoder per layer (non-orthogonal): coefficients are latent activations, directions are decoder rows."""
    def __init__(self, saes):
        self.s = saes

    def coeffs(self, P):
        return {l: self.s[l].encode(P.acts["corr"][:, l]) - self.s[l].encode(P.acts["clean"][:, l]) for l in LAYERS}

    def patch(self, l, cur, twin, ix):
        dz = self.s[l].encode(twin) - self.s[l].encode(cur)
        return cur + dz[:, ix] @ self.s[l].dirs()[ix]

    def grad_proj(self, G):
        return {l: G[l] @ self.s[l].dirs().T for l in LAYERS}


@torch.no_grad()
def unit_count(D, V, basis, target, rng_tag):
    """The (s)/(t) rule in a basis. Returns n80, curve, confirmation effect with interval."""
    n_per = basis.Q[0].shape[1] if isinstance(basis, Ortho) else basis.s[0].n
    dzD = basis.coeffs(D)
    gp = basis.grad_proj(D.G)
    attr = torch.stack([-(gp[l] * dzD[l]).mean(0) / D.gap for l in LAYERS]).cpu().numpy().ravel()  # (5 * n_per,)
    top = np.argsort(-attr)[:N_EXACT]
    exact = np.array([D.effect(run_rep(D, basis, C.by_layer([f], n_per, DEV))) for f in top])
    pos = [int(top[i]) for i in np.argsort(-exact) if exact[i] > 0]
    seen = set(pos)
    order = pos + [int(f) for f in np.argsort(-attr) if int(f) not in seen]
    curve, n80 = [], None
    for k in neuron_ks(len(order)):
        e = D.effect(run_rep(D, basis, C.by_layer(order[:k], n_per, DEV)))
        curve.append([k, e])
        if e >= target:
            n80 = k
            break
    res = {"n80": n80, "curve": curve, "n_exact_positive": len(pos), "units_per_layer": n_per}
    if n80:
        mg = run_rep(V, basis, C.by_layer(order[:n80], n_per, DEV))
        res["confirm_effect"] = V.effect(mg)
        res["confirm_ci95"] = C.boot(lambda ix: V.effect(mg, mask=ix), V.P["g"], N_BOOT, SEED)
    log(rng_tag, {"n80": n80, "conf": round(res.get("confirm_effect", float("nan")), 3)})
    return res


def greedy_dirs(D, V, target):
    """Contrast SVD directions, greedy allocation over layers, steps of one direction."""
    dirs = {}
    for l in LAYERS:
        X = (D.acts["clean"][:, l] - D.acts["corr"][:, l]).float()
        dirs[l] = torch.linalg.svd(X, full_matrices=False)[2][:64].contiguous()
    cnt = {l: 0 for l in LAYERS}

    def eff(P, c):
        sub = {l: dirs[l][:c[l]].T.contiguous() for l in LAYERS if c[l]}
        return P.effect(P.run("clean", subspace=sub, src="corr")) if sub else 0.0
    curve, e = [], 0.0
    while e < target and sum(cnt.values()) < 5 * 64:
        best = max((eff(D, {**cnt, l: cnt[l] + 1}), l) for l in LAYERS if cnt[l] < 64)
        e, l = best
        cnt[l] += 1
        curve.append([sum(cnt.values()), e, dict(cnt)])
    res = {"d80f": sum(cnt.values()) if e >= target else None, "allocation": {str(l): c for l, c in cnt.items()}, "curve": curve}
    if res["d80f"]:
        sub = {l: dirs[l][:cnt[l]].T.contiguous() for l in LAYERS if cnt[l]}
        mg = V.run("clean", subspace=sub, src="corr")
        res["confirm_effect"] = V.effect(mg)
        res["confirm_ci95"] = C.boot(lambda ix: V.effect(mg, mask=ix), V.P["g"], N_BOOT, SEED)
    log("dirs", {"d80f": res["d80f"], "alloc": res["allocation"]})
    return res


@torch.no_grad()
def collect(model, games, layer, max_rows=None):
    mv, _, ln = games
    rows = []
    for i in range(0, len(ln), 256):
        tok = tokens_from_moves(torch.as_tensor(mv[i:i + 256])).to(DEV)
        lnb = torch.as_tensor(ln[i:i + 256], device=DEV)
        valid = torch.arange(42, device=DEV)[None] < lnb[:, None]
        keep = {}

        def hook(l, a, g, u):
            if l == layer:
                keep["a"] = a[:, :42][valid].half()
            return a
        model(tok, hook=hook)
        rows.append(keep["a"])
    X = torch.cat(rows)
    return X if max_rows is None else X[:max_rows]


class TopKSAE(torch.nn.Module):
    def __init__(self, d, n, k, scale, mean):
        super().__init__()
        self.n, self.k, self.scale = n, k, scale
        self.b_dec = torch.nn.Parameter(mean / scale)
        W = torch.randn(n, d, device=mean.device); W = W / W.norm(dim=1, keepdim=True)
        self.W_dec = torch.nn.Parameter(W.clone())
        self.W_enc = torch.nn.Parameter(W.T.clone())
        self.b_enc = torch.nn.Parameter(torch.zeros(n, device=mean.device))

    def pre(self, x):
        return (x / self.scale - self.b_dec) @ self.W_enc + self.b_enc

    def encode(self, x):
        p = self.pre(x.float())
        v, i = p.topk(self.k, dim=-1)
        return torch.zeros_like(p).scatter_(-1, i, torch.relu(v))

    def decode_scaled(self, z):
        return z @ self.W_dec + self.b_dec

    def dirs(self):  # decoder rows in activation units
        return self.W_dec * self.scale


def train_sae(X, Xh):
    d = X.shape[1]; n = SAE["latents_mult"] * d
    Xf = X.float()
    scale = float(Xf.pow(2).sum(1).mean().sqrt() / np.sqrt(d))
    sae = TopKSAE(d, n, SAE["k"], scale, Xf.mean(0))
    opt = torch.optim.Adam(sae.parameters(), lr=SAE["lr"])
    since = torch.zeros(n, device=DEV)
    g = torch.Generator(device=DEV).manual_seed(SEED)
    for step in range(SAE["steps"]):
        x = X[torch.randint(0, len(X), (SAE["batch"],), device=DEV, generator=g)].float()
        xs = x / scale
        p = sae.pre(x)
        v, i = p.topk(SAE["k"], dim=-1)
        z = torch.zeros_like(p).scatter_(-1, i, torch.relu(v))
        rec = sae.decode_scaled(z)
        err = xs - rec
        loss = err.pow(2).sum(1).mean() / xs.var(0).sum()
        fired = (z > 0).any(0)
        since = torch.where(fired, torch.zeros_like(since), since + SAE["batch"])
        dead = since > SAE["dead_after"]
        if dead.any():
            pd = p.masked_fill(~dead[None], -1e9)
            va, ia = pd.topk(min(SAE["aux_k"], int(dead.sum())), dim=-1)
            za = torch.zeros_like(p).scatter_(-1, ia, torch.relu(va))
            aux = (err.detach() - za @ sae.W_dec).pow(2).sum(1).mean() / xs.var(0).sum()
            loss = loss + SAE["aux_coef"] * aux
        opt.zero_grad(set_to_none=True); loss.backward(); opt.step()
        with torch.no_grad():
            sae.W_dec.data /= sae.W_dec.data.norm(dim=1, keepdim=True)
    with torch.no_grad():
        Z = torch.cat([sae.encode(Xh[i:i + 8192]) for i in range(0, len(Xh), 8192)])
        R = torch.cat([sae.decode_scaled(Z[i:i + 8192]) * scale for i in range(0, len(Z), 8192)])
        H = Xh.float()
        fvu = float((H - R).pow(2).sum() / (H - H.mean(0)).pow(2).sum())
        dead_share = float(((Z > 0).sum(0) == 0).float().mean())
        l0 = float((Z > 0).sum(1).float().mean())
    sae.requires_grad_(False)
    return sae, {"fvu": fvu, "dead_share": dead_share, "l0": l0, "scale": scale}


def main():
    t0 = time.time()
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    model = ns.load_model(DEV)
    Fd = model.cfg["d_ff"]
    P = {}
    for sp in ("analysis", "val"):
        mv, _, ln = ns.load_games(sp, K["n_games"])
        allp = C.block_pairs(mv, ln, SEED, 10 ** 7, K["min_stones"])
        for i, o in enumerate(ORS):  # same pair selection as 39 (t)
            idx = np.flatnonzero(allp["orient"] == i)
            if len(idx) > MAX_PER:
                idx = np.sort(rng.choice(idx, MAX_PER, replace=False))
            m = np.zeros(len(allp["t"]), dtype=bool); m[idx] = True
            P[(sp, o)] = C.Patcher(model, C.subset(allp, m), DEV, K["bs"])
    for o in ORS:
        P[("analysis", o)].G = per_pair_grads(P[("analysis", o)])
    res = {"smoke": SMOKE, "bases": BASES, "n_pairs": {f"{sp}/{o}": P[(sp, o)].N for (sp, o) in P}}

    basis = {}
    if "neurons" in BASES:
        basis["neurons"] = Ortho({l: torch.eye(Fd, device=DEV) for l in LAYERS})
    if "rot" in BASES:
        for s in ROT_SEEDS:
            gq = np.random.default_rng(1000 + s)
            basis[f"rot{s}"] = Ortho({l: torch.linalg.qr(torch.as_tensor(gq.standard_normal((Fd, Fd)), dtype=torch.float32, device=DEV))[0]
                                      for l in LAYERS})
    if "pca" in BASES:
        g_an = ns.load_games("analysis", PCA_GAMES)
        Qp, var = {}, {}
        for l in LAYERS:
            X = collect(model, g_an, l).float()
            ev, evec = torch.linalg.eigh(torch.cov(X.T))
            Qp[l] = evec.flip(1).contiguous(); var[str(l)] = (ev.flip(0)[:20] / ev.sum()).tolist()
        basis["pca"] = Ortho(Qp)
        res["pca_top20_variance_share"] = var
    if "sae" in BASES:
        tr = ns.load_games("train", SAE["games"])
        held = ns.load_games("val", 4000)
        saes, info = {}, {}
        for l in LAYERS:
            X = collect(model, tr, l)
            Xh = collect(model, held, l, SAE["heldout_positions"])
            torch.manual_seed(SEED + l)
            saes[l], info[str(l)] = train_sae(X, Xh)
            del X
            log("sae", l, info[str(l)])
        adequate = all(v["fvu"] <= ADEQ["fvu"] and v["dead_share"] <= ADEQ["dead"] for v in info.values())
        res["sae"] = {"config": SAE, "adequacy_bar": ADEQ, "layers": info, "adequate": adequate}
        basis["sae"] = Dict(saes)

    for o in ORS:
        D, V = P[("analysis", o)], P[("val", o)]
        allN = {l: torch.arange(Fd, device=DEV) for l in LAYERS}
        e_all = D.effect(D.run("clean", neurons=allN, src="corr"))
        target = 0.8 * e_all
        r = {"E_all_disc": e_all, "E_all_val": V.effect(V.run("clean", neurons=allN, src="corr")), "target": target}
        for name, b in basis.items():
            r[name] = unit_count(D, V, b, target, f"{o}/{name}")
        if "dirs" in BASES:
            r["dirs"] = greedy_dirs(D, V, target)
        res[o] = r
        if DEV == "cuda":
            torch.cuda.empty_cache()

    def get(o, name):
        return res[o].get(name, {}).get("n80")
    summ = {o: {name: get(o, name) for name in basis} for o in ORS}
    for o in ORS:
        rots = [get(o, f"rot{s}") for s in ROT_SEEDS if f"rot{s}" in basis]
        summ[o]["rot_median"] = (None if any(v is None for v in rots) else float(np.median(rots))) if rots else None
        summ[o]["rot_never"] = bool(rots) and any(v is None for v in rots)
        if "dirs" in res[o]:
            summ[o]["d80f"] = res[o]["dirs"]["d80f"]
    res["summary"] = summ
    pred = {}
    if "neurons" in basis and "rot1" in basis:
        pred["x1"] = bool(all(summ[o]["rot_never"] or (summ[o]["rot_median"] is not None and summ[o]["neurons"] is not None
                                                        and summ[o]["rot_median"] >= 1.5 * summ[o]["neurons"]) for o in ORS))
    if "sae" in basis and "neurons" in basis:
        pred["x2"] = (bool(all(get(o, "sae") is not None and get(o, "neurons") is not None and get(o, "sae") <= get(o, "neurons") / 2 for o in ORS))
                      if res["sae"]["adequate"] else None)
    if "dirs" in BASES and all(k in basis for k in ("neurons", "rot1", "pca", "sae")):
        def others(o):
            v = [get(o, "neurons"), summ[o]["rot_median"], get(o, "pca"), get(o, "sae")]
            return [x if x is not None else float("inf") for x in v]
        pred["x3"] = bool(all(summ[o]["d80f"] is not None and summ[o]["d80f"] < min(others(o)) for o in ORS))
    if "pca" in basis and "rot1" in basis:
        def within2(o):
            a, b = get(o, "pca"), summ[o]["rot_median"]
            if a is None and summ[o]["rot_never"]:
                return True
            return a is not None and b is not None and b / 2 <= a <= 2 * b
        pred["x4"] = bool(all(within2(o) for o in ORS))
    if "dirs" in BASES:
        coarse = {}
        f = config.results_dir(CFG) / "orientation_followup.json"
        if f.exists():
            t = json.loads(f.read_text())["summary"]["D80"]
            coarse = {o: t[o] for o in ORS}
        d = {o: summ[o]["d80f"] for o in ORS}
        pred["x5"] = bool(all(v is not None for v in d.values()) and d["vertical"] < d["horizontal"] < d["diagonal"]
                          and all(coarse.get(o) is None or d[o] <= coarse[o] for o in ORS))
        res["coarse_d80"] = coarse
    if os.environ.get("C4N_MODEL") and "neurons" in basis and "rot1" in basis:
        pred["x9_this_model"] = bool(all(summ[o]["rot_never"] or (summ[o]["rot_median"] is not None and summ[o]["neurons"] is not None
                                                                  and summ[o]["rot_median"] >= 1.5 * summ[o]["neurons"]) for o in ("horizontal", "diagonal")))
    res["predictions_hold"] = pred
    res["seconds"] = round(time.time() - t0, 1)
    OUT.write_text(json.dumps(res, indent=1))
    provenance.write(OUT, {**K, "bases": BASES, "n_exact": N_EXACT, "max_per": MAX_PER, "rot_seeds": ROT_SEEDS, "sae": SAE,
                           "pca_games": PCA_GAMES, "n_boot": N_BOOT})
    log("summary", summ, "predictions", pred, f"wrote {OUT} in {res['seconds']}s")


if __name__ == "__main__":
    main()
