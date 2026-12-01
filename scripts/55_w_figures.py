"""PLAN addendum (w): two static figures from results/w_summary.json and results/progress.json (light file work; needs matplotlib:
`uv run --with matplotlib python scripts/55_w_figures.py`). Writes results/figures/w_ladder.{png,pdf}, w_progress.{png,pdf}."""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from c4n import config

sys.path.insert(0, str(config.ROOT / "scripts"))
import mpl_style as S  # noqa: E402

R = config.ROOT / "results"
OUT = R / "figures"
OUT.mkdir(exist_ok=True)
S.apply()
OR = ["vertical", "horizontal", "diagonal"]


def ladder():
    w = json.loads((R / "w_summary.json").read_text())["W2_ladder"]
    ds = sorted(int(d) for d in w)
    fig, axs = plt.subplots(1, 3, figsize=(10, 3.4), sharey=True)
    for ax, o in zip(axs, OR):
        ax.plot(ds, [w[str(d)]["N80"][o] for d in ds], "o-", color=S.PALETTE[3], label="neurons (N80)")
        ax.plot(ds, [w[str(d)]["D80"][o] for d in ds], "o-", color=S.PALETTE[0], label="directions (D80)")
        ax.set_xscale("log", base=2); ax.set_yscale("log"); ax.set_xticks(ds); ax.set_xticklabels([str(d) for d in ds])
        ax.set_title(f"{o} threats", loc="left"); ax.set_xlabel("d_model (6 layers, d_ff = 4 d_model)")
    axs[0].set_ylabel("units for 80% of the push (layers 0-4)"); axs[0].legend(frameon=False, loc="upper left")
    fig.suptitle("Wider models need the same number of directions but many more neurons", x=0.01, ha="left")
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"w_ladder.{ext}", dpi=300)


def progress():
    p = json.loads((R / "progress.json").read_text())
    h = {r["step"]: r for r in json.loads((R / "progress_heuristic.json").read_text())["checkpoints"]}
    st = p["steps"]
    xs = [max(s, 10) for s in st]
    sr = p["series"]
    fig, axs = plt.subplots(2, 1, figsize=(8, 6.2), sharex=True)
    a = axs[0]
    a.plot(xs, sr["block_vertical"], "o-", color=S.PALETTE[0], label="blocks vertical threats")
    a.plot(xs, sr["block_horizontal"], "o-", color=S.PALETTE[1], label="blocks horizontal threats")
    a.plot(xs, sr["block_diagonal"], "o-", color=S.PALETTE[2], label="blocks diagonal threats")
    a.plot(xs, [h[s]["control_plays_last_col"] for s in st], "--", color=S.PALETTE[3], label="replies in the last column (ordinary positions)")
    a.set_ylabel("share of positions"); a.legend(frameon=False, fontsize=8, loc="lower right"); a.set_title("Behaviour", loc="left")
    b = axs[1]
    norm = lambda y: [None if v is None else v for v in y]
    b.plot(xs, sr["b_l0h2"], "o-", color=S.PALETTE[0], label="L0H2 share on the last mover's moves")
    b.plot(xs, norm(sr["c2_refit_dirs"]), "o-", color=S.PALETTE[1], label="15 directions refit at the checkpoint")
    b.plot(xs, norm(sr["c1_final_dirs"]), "o--", color=S.PALETTE[1], label="the final model's 15 directions")
    b.plot(xs, sr["a_board"], "o-", color=S.PALETTE[2], label="board probe after layer 3 attention")
    mx = max(sr["d_alarm_act"])
    b.plot(xs, [v / mx for v in sr["d_alarm_act"]], "o-", color=S.PALETTE[3], label="alarm activation on threats (scaled)")
    b.set_xscale("log"); b.set_xlabel("training step (step 0 drawn at 10)"); b.set_ylabel("value")
    b.legend(frameon=False, fontsize=8, loc="upper left"); b.set_title("Progress measures", loc="left")
    fig.suptitle("A shortcut blocks vertical threats by step 25; the circuit starts at steps 300-600 and keeps strengthening to ~3,000", x=0.01, ha="left")
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"w_progress.{ext}", dpi=300)


if __name__ == "__main__":
    ladder(); progress()
    print("wrote", OUT / "w_ladder.png", OUT / "w_progress.png")
