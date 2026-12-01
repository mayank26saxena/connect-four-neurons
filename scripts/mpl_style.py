"""Matplotlib style for static (paper) versions of research-blog figures. Same tokens as tokens.css.

Usage in a figure script:
    from mpl_style import apply, TOKENS, PALETTE, whisk, axis_top
    apply()
Then draw with direct labels, interval whiskers and hairline grids; save PDF (fonts embedded) and PNG at 300 dpi.
"""
import matplotlib.pyplot as plt

TOKENS = dict(ink="#1d272a", ink2="#4a5458", muted="#687275", rule="#e3e1da", axis="#b9bec6", accent="#2563b0")
# Fixed-order categorical palette, validated with the dataviz skill's validate_palette.js (light). The 4th slot is a neutral grey for
# "other / no usable answer"; it fails the chroma floor by design and must always carry a direct label.
PALETTE = ["#2563b0", "#d09017", "#c9503a", "#8a9194"]


def apply():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 8.5, "text.color": TOKENS["ink"], "axes.edgecolor": TOKENS["axis"],
        "axes.labelcolor": TOKENS["ink2"], "xtick.color": TOKENS["muted"], "ytick.color": TOKENS["ink"], "xtick.labelsize": 7.5,
        "ytick.labelsize": 8.5, "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.facecolor": "white",
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "axes.spines.bottom": False,
    })


def axis_top(ax, xlim, ticks, fmt=lambda t: f"{t:g}"):
    """Ticks on top in monospace, hairline vertical grid, no tick marks."""
    ax.set_xlim(*xlim)
    ax.set_xticks(ticks)
    ax.set_xticklabels([fmt(t) for t in ticks], fontfamily="monospace")
    ax.xaxis.tick_top()
    ax.tick_params(axis="both", length=0)
    ax.grid(axis="x", color=TOKENS["rule"], lw=0.6)
    ax.set_axisbelow(True)


def whisk(ax, lo, hi, y, color, cap=0.09):
    """Interval whisker with end caps, drawn under the point."""
    ax.plot([lo, hi], [y, y], color=color, lw=1, alpha=0.55)
    for v in (lo, hi):
        ax.plot([v, v], [y - cap, y + cap], color=color, lw=1, alpha=0.55)
