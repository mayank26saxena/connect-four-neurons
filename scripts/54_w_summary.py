"""PLAN addendum (w): score (w-1)-(w-12) from the result files and write results/w_summary.json. Light file work only.
Reads results/{rates,orientation_followup,vertical_map}.json of the main model (rates from results/w/main), results/w/<model>/*,
results/progress.json and, for context, the post-hoc results/progress_heuristic.json."""
import json

import numpy as np
from scipy.stats import spearmanr

from c4n import config

R = config.ROOT / "results"
W = R / "w"
OR = ["vertical", "horizontal", "diagonal"]
SEEDS = ["main_s2", "main_s3"]
LADDER = {64: "L6d64", 128: "L6d128", 192: "L6d192", 256: "main", 512: "L6d512"}


def load(p):
    return json.loads(p.read_text())


def orient(name):
    return load(R / "orientation_followup.json") if name == "main" else load(W / name / "orientation_followup.json")


def vmap(name):
    return load(R / "vertical_map.json") if name == "main" else load(W / name / "vertical_map.json")


def rates(name):
    return load(W / name / "rates.json")["rates"]


def main():
    out, pred = {}, {}
    main_r, main_v, main_o = rates("main"), vmap("main"), orient("main")
    # W1 seeds
    seeds = {}
    for s in SEEDS:
        r, v, o = rates(s), vmap(s), orient(s)
        sm = o["summary"]
        u5 = v["u5_switches"]
        acc, rnd = u5["accuracy"], u5["random_readout_median"]
        seeds[s] = {
            "rates": r, "gate": bool(abs(r["control"] - main_r["control"]) <= 0.03 and r["vertical"] >= 0.95),
            "V": v["circuit"]["size"], "V_compact": v["circuit"]["compact"], "V_by_layer": v["circuit"]["by_layer"],
            "R": len(v["u3_alarms"]["neurons"]), "alarm_share": v["u3_alarms"]["share_promote_equals_best_col"],
            "gathering_head": v.get("gathering_head", {}).get("head"),
            "N80": sm["N80"], "D80": sm["D80"], "N80_over_D80": sm["N80_over_D80"],
            "readout_drop_vertical": acc["none"]["vertical"] - acc["readout"]["vertical"],
            "random_readout_drop_vertical": acc["none"]["vertical"] - rnd["vertical"],
            "switches": acc,
        }
    out["W1_seeds"] = seeds
    ok = [s for s in SEEDS if seeds[s]["gate"]]
    pred["w1"] = len(ok) == len(SEEDS)
    pred["w2"] = bool(ok) and all(seeds[s]["V_compact"] and 27 <= seeds[s]["V"] <= 106 for s in ok)
    pred["w3"] = bool(ok) and all(seeds[s]["alarm_share"] >= 0.75 for s in ok)
    d_main = main_o["summary"]["D80"]
    pred["w4"] = bool(ok) and all(
        (d := seeds[s]["D80"])["vertical"] < d["horizontal"] <= d["diagonal"]
        and all(d[o] is not None and d_main[o] / 2 <= d[o] <= 2 * d_main[o] for o in OR) for s in ok)
    pred["w5"] = bool(ok) and all(max(OR, key=lambda o: seeds[s]["N80_over_D80"][o] or -1) == "vertical" for s in ok)
    pred["w6"] = bool(ok) and all(seeds[s]["readout_drop_vertical"] >= 0.15 and seeds[s]["random_readout_drop_vertical"] <= 0.02 for s in ok)
    # W2 width ladder
    lad = {}
    for d, name in LADDER.items():
        r, sm = rates(name), orient(name)["summary"]
        lad[d] = {"model": name, "rates": r, "gated": {o: bool(r[o] >= 0.80) for o in OR},
                  "N80": sm["N80"], "D80": sm["D80"], "N80_over_D80": sm["N80_over_D80"],
                  "E_all_val": {o: orient(name)["layers0-4"][o]["E_all_val"] for o in OR}}
    out["W2_ladder"] = {str(d): v for d, v in lad.items()}
    rho = {}
    for o in OR:
        xs = [(d, lad[d]["N80_over_D80"][o]) for d in sorted(lad) if lad[d]["gated"][o] and lad[d]["N80_over_D80"][o] is not None]
        rho[o] = {"n": len(xs), "rho": float(spearmanr([a for a, _ in xs], [b for _, b in xs]).statistic) if len(xs) >= 3 else None,
                  "points": xs}
    out["W2_spearman_width_vs_ratio"] = rho
    hd = [rho[o]["rho"] for o in ("horizontal", "diagonal")]
    pred["w7"] = bool(all(x is not None and x <= -0.8 for x in hd))
    out["w7_opposite"] = bool(all(x is not None and x >= 0.8 for x in hd))
    pred["w8"] = bool(all(
        lad[d]["D80"][o] is not None and lad[d]["D80"]["vertical"] is not None and lad[d]["D80"][o] >= 2 * lad[d]["D80"]["vertical"]
        for d in lad for o in ("horizontal", "diagonal") if lad[d]["gated"][o] and lad[d]["gated"]["vertical"]))
    # W3 progress
    pg = load(R / "progress.json")
    for k in ("w9", "w10", "w11", "w12"):
        pred[k] = pg["predictions_hold"][k]
    out["W3_crossings"] = pg["crossings"]
    out["W3_block_vertical_50"] = pg["block_vertical_50"]
    hp = R / "progress_heuristic.json"
    if hp.exists():
        out["W3_posthoc_last_col"] = load(hp)["checkpoints"]
    out["predictions_hold"] = pred
    out["n_hold"] = int(sum(pred.values())); out["n_total"] = len(pred)
    (R / "w_summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({"predictions": pred, "seeds": {s: {k: seeds[s][k] for k in ("V", "R", "alarm_share", "gathering_head", "N80", "D80")} for s in SEEDS},
                      "ladder": {d: {"N80": lad[d]["N80"], "D80": lad[d]["D80"]} for d in lad}, "rho": {o: rho[o]["rho"] for o in OR}}, indent=1))


if __name__ == "__main__":
    main()
