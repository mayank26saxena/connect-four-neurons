"""PLAN addendum (x): score (x-1)-(x-9) from the result files and write results/x_summary.json. Light file work only.
Reads results/bases.json (X1), results/resample_switches.json (X2), results/w/<m>/ and results/x/<m>/ rates.json and
orientation_followup.json (X3), and results/w/L6d64|L6d512/bases.json (x-9)."""
import json

from scipy.stats import spearmanr

from c4n import config

R = config.ROOT / "results"
OR = ["vertical", "horizontal", "diagonal"]
# (width, results folder): every model on the ladder recipe or the main recipe at width 256 (PLAN said 10; the list has 11)
MODELS = [(64, "w/L6d64"), (64, "x/L6d64_s2"), (128, "w/L6d128"), (128, "x/L6d128_s2"), (192, "w/L6d192"), (192, "x/L6d192_s2"),
          (256, "."), (256, "w/main_s2"), (256, "w/main_s3"), (512, "w/L6d512"), (512, "x/L6d512h16")]
PAIRS = [("x/L6d64_s2", "w/L6d64"), ("x/L6d128_s2", "w/L6d128"), ("x/L6d192_s2", "w/L6d192"), ("x/L6d512h16", "w/L6d512")]


def load(p):
    return json.loads((R / p).read_text())


def rates(m):
    return load(("w/main" if m == "." else m) + "/rates.json")["rates"]


def summ(m):
    return load(f"{m}/orientation_followup.json")["summary"]


def main():
    out, pred = {}, {}
    b = load("bases.json")
    out["X1"] = {"summary": b["summary"], "sae": b.get("sae", {}).get("layers"), "sae_adequate": b.get("sae", {}).get("adequate"),
                 "confirm": {o: {k: {kk: v.get(kk) for kk in ("n80", "d80f", "confirm_effect", "confirm_ci95")}
                                 for k, v in b[o].items() if isinstance(v, dict)} for o in OR}}
    pred.update(b["predictions_hold"])
    sw = load("resample_switches.json")
    out["X2"] = {k: sw[k] for k in ("none", "resample", "mean", "random_readout_median", "random_directions_median", "n_positions")}
    pred.update(sw["predictions_hold"])
    lad = []
    for w, m in MODELS:
        r, s = rates(m), summ(m)
        lad.append({"width": w, "model": m, "rates": r, "gated": {o: bool(r[o] >= 0.80) for o in OR}, "N80": s["N80"], "D80": s["D80"],
                    "ratio": s["N80_over_D80"]})
    out["X3_models"] = lad
    by = {x["model"]: x for x in lad}
    close = {}
    for new, old in PAIRS:
        a, c = by[new], by[old]
        close[new] = {o: (abs(a["D80"][o] - c["D80"][o]) <= 10 if (a["gated"][o] and c["gated"][o] and a["D80"][o] and c["D80"][o]) else None)
                      for o in OR}
    rho = {}
    for o in OR:
        xs = [(x["width"], x["ratio"][o]) for x in lad if x["gated"][o] and x["ratio"][o] is not None]
        rho[o] = {"n": len(xs), "rho": float(spearmanr([a for a, _ in xs], [v for _, v in xs]).statistic) if len(xs) >= 3 else None}
    out["X3_d80_close"] = close; out["X3_spearman"] = rho
    pred["x7"] = bool(all(v is not False for c in close.values() for v in c.values())
                      and all(rho[o]["rho"] is not None and rho[o]["rho"] >= 0.8 for o in ("horizontal", "diagonal")))
    n_new, n_old = by["x/L6d512h16"]["N80"]["vertical"], by["w/L6d512"]["N80"]["vertical"]
    pred["x8"] = bool(n_new is not None and n_old / 2 <= n_new <= 2 * n_old)
    x9 = {}
    for m in ("w/L6d64", "w/L6d512"):
        f = R / m / "bases.json"
        if f.exists():
            bb = load(f"{m}/bases.json")
            x9[m] = {"summary": bb["summary"], "holds": bb["predictions_hold"].get("x9_this_model")}
        elif (R / m / "bases_additive.json").exists():  # first run's additive patch only; not scored
            bb = load(f"{m}/bases_additive.json")
            x9[m] = {"summary": bb["summary"], "holds": None, "patch": "additive (not scored)"}
    out["x9"] = x9
    sc = [v["holds"] for v in x9.values() if v["holds"] is not None]
    pred["x9"] = (bool(all(sc)) if sc and not all(sc) else None) if len(sc) < 2 else bool(all(sc))
    # one failing replacement-patch model already fails x9; otherwise it waits for both models
    out["predictions_hold"] = pred
    out["n_hold"] = sum(1 for v in pred.values() if v is True); out["n_scored"] = sum(1 for v in pred.values() if v is not None)
    (R / "x_summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({"predictions": pred, "spearman": rho, "d80_close": close}, indent=1))


if __name__ == "__main__":
    main()
