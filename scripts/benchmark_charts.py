"""Render the three ThetaRelay held-out benchmark charts as 1600x900 PNGs in docs/assets/.

Run from the repo root:
    uv run --no-project --with matplotlib python scripts/benchmark_charts.py
"""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "benchmarks/heldout-30/results.csv"
OUT = ROOT / "docs" / "assets"

BG = "#0d1117"
PRIMARY = "#f0f6fc"
MUTED = "#8b949e"
GRID = "#21262d"
SPINE = "#30363d"
BLUE = "#338ced"
FOOTER = (
    "SWE-bench Verified · 30 held-out tasks · Pi agent · Claude Opus 5.5 + Haiku 5.5 "
    "on Amazon Bedrock · github.com/thetaplex/thetarelay"
)

plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Helvetica Neue", "DejaVu Sans"]

# ---- data -----------------------------------------------------------------

with CSV.open(newline="") as f:
    TASKS = {}
    for row in csv.DictReader(f):
        TASKS.setdefault(row["instance_id"], {})[row["arm"]] = row

OPUS = [float(t["opus"]["cost_usd"]) for t in TASKS.values()]
TR = [float(t["thetarelay"]["cost_usd"]) for t in TASKS.values()]
MEAN_OPUS = sum(OPUS) / len(OPUS)
MEAN_TR = sum(TR) / len(TR)
SOLVED_OPUS = sum(t["opus"]["resolved"] == "True" for t in TASKS.values())
SOLVED_TR = sum(t["thetarelay"]["resolved"] == "True" for t in TASKS.values())
PCT_DROP = round((1 - MEAN_TR / MEAN_OPUS) * 100)
N_CHEAPER = sum(o > t for o, t in zip(OPUS, TR, strict=True))
HOLLOW = [
    task
    for task, t in TASKS.items()
    if t["opus"]["resolved"] == "True" and t["thetarelay"]["resolved"] != "True"
]
LIM = max(OPUS + TR) * 1.08


# ---- shared styling -------------------------------------------------------


def new_fig():
    return plt.figure(figsize=(16, 9), dpi=100, facecolor=BG)


def style(ax, label_size=15):
    ax.set_facecolor(BG)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(SPINE)
    ax.tick_params(colors=MUTED, labelsize=label_size, length=0)


def header(fig, title, subtitle):
    fig.text(0.06, 0.93, title, fontsize=30, fontweight="bold", color=PRIMARY, ha="left", va="top")
    fig.text(0.06, 0.85, subtitle, fontsize=17, color=MUTED, ha="left", va="top")
    fig.text(0.06, 0.03, FOOTER, fontsize=13, color=MUTED, ha="left", va="bottom")


def save(fig, name):
    fig.savefig(OUT / name, dpi=100, facecolor=fig.get_facecolor())
    print(f"wrote {OUT / name}")


def dollars(v, _pos=None):
    return f"${v:.2f}"


# ---- chart 1: mean cost per task -----------------------------------------


def chart_cost_per_task():
    fig = new_fig()
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.40, right=0.96)
    ax = fig.add_subplot(111)
    style(ax)

    ys = [1, 0]
    means = [MEAN_OPUS, MEAN_TR]
    lows = [0.123, 0.089]
    highs = [0.189, 0.142]
    ax.barh(ys, means, height=0.5, color=[MUTED, BLUE])
    ax.errorbar(
        means,
        ys,
        xerr=[
            [m - lo for m, lo in zip(means, lows, strict=True)],
            [hi - m for m, hi in zip(means, highs, strict=True)],
        ],
        fmt="none",
        ecolor=PRIMARY,
        alpha=0.6,
        capsize=8,
    )
    ax.text(highs[0] + 0.008, ys[0], f"${MEAN_OPUS:.3f}", va="center", fontsize=20, color=PRIMARY)
    ax.text(
        highs[1] + 0.008,
        ys[1],
        f"${MEAN_TR:.3f}  (\u2212{PCT_DROP}%)",
        va="center",
        fontsize=20,
        color=PRIMARY,
    )

    ax.set_xlim(0, 0.22)
    ax.set_xticks([0, 0.05, 0.10, 0.15, 0.20])
    ax.set_ylim(-0.5, 1.5)
    ax.set_yticks(ys)
    ax.set_yticklabels(
        [
            f"Opus only  ·  {SOLVED_OPUS}/30 solved",
            f"ThetaRelay (Opus + Haiku)  ·  {SOLVED_TR}/30 solved",
        ],
        fontsize=20,
        color=PRIMARY,
    )
    ax.xaxis.set_major_formatter(FuncFormatter(dollars))
    ax.set_xlabel("Mean cost per task (95% CI)", color=MUTED, fontsize=16, labelpad=12)

    header(
        fig,
        "27% lower cost per task",
        "One fewer task solved; the gap in solved tasks is not significant "
        "(95% CI \u221214.7 to +6.4 pp)",
    )
    save(fig, "cost-per-task.png")


# ---- chart 2: per-task scatter -------------------------------------------


def chart_per_task_cost():
    fig = new_fig()
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.10, right=0.96)
    ax = fig.add_subplot(111)
    style(ax)

    ax.plot([0, LIM], [0, LIM], linestyle="--", color=MUTED, linewidth=1.5, zorder=1)
    ax.text(LIM * 0.97, LIM * 0.97, "same cost", ha="right", va="bottom", fontsize=13, color=MUTED)

    filled = [task for task in TASKS if task not in HOLLOW]
    ax.scatter(
        [float(TASKS[t]["opus"]["cost_usd"]) for t in filled],
        [float(TASKS[t]["thetarelay"]["cost_usd"]) for t in filled],
        s=110,
        color=BLUE,
        edgecolors=BG,
        linewidths=2,
        zorder=3,
    )
    for task in HOLLOW:
        o = float(TASKS[task]["opus"]["cost_usd"])
        t = float(TASKS[task]["thetarelay"]["cost_usd"])
        ax.scatter(
            [o],
            [t],
            s=160,
            facecolors="none",
            edgecolors=BLUE,
            linewidths=2.5,
            zorder=4,
        )
        ax.annotate(
            task,
            xy=(o, t),
            xytext=(60, -60),
            textcoords="offset points",
            fontsize=14,
            color=PRIMARY,
            arrowprops={"arrowstyle": "-", "color": MUTED, "linewidth": 0.8},
        )

    ax.set_xlim(0, LIM)
    ax.set_ylim(0, LIM)
    ax.xaxis.set_major_formatter(FuncFormatter(dollars))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: "" if v == 0 else dollars(v)))
    ax.xaxis.set_major_locator(MaxNLocator(6))
    ax.yaxis.set_major_locator(MaxNLocator(6))
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.set_xlabel("Opus only, cost per task", color=MUTED, fontsize=16, labelpad=12)
    ax.set_ylabel("ThetaRelay (Opus + Haiku), cost per task", color=MUTED, fontsize=16, labelpad=12)

    header(
        fig,
        f"Cheaper on {N_CHEAPER} of 30 tasks",
        "Each dot is one task. Below the line, ThetaRelay (Opus + Haiku) cost less than Opus only. "
        "Hollow: solved by Opus only.",
    )
    save(fig, "per-task-cost.png")


# ---- chart 3: share of turns sent to Haiku -------------------------------


def chart_lite_share():
    steps = [
        ("Final reply (text only)", 73.3, 30),
        ("Run a command", 60.7, 28),
        ("Edit a file", 23.7, 114),
        ("Read or search", 8.3, 96),
        ("Irreversible command", 0.0, 2),
    ]
    fig = new_fig()
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.30, right=0.96)
    ax = fig.add_subplot(111)
    style(ax)

    ys = list(range(len(steps)))[::-1]
    shares = [s[1] for s in steps]
    ax.barh(ys, shares, height=0.5, color=BLUE)
    for y, (_, share, turns) in zip(ys, steps, strict=True):
        ax.text(
            share + 1, y, f"{share:.0f}%  ·  {turns} turns", va="center", fontsize=16, color=PRIMARY
        )

    ax.set_xlim(0, 100)
    ax.set_ylim(-0.5, len(steps) - 0.5)
    ax.set_yticks(ys)
    ax.set_yticklabels([s[0] for s in steps], fontsize=18, color=PRIMARY)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:.0f}%"))
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Share of turns sent to Haiku", color=MUTED, fontsize=16, labelpad=12)

    header(
        fig,
        "Haiku takes the routine steps",
        "ThetaRelay (Opus + Haiku): 27% of all requests went to Haiku. Hard steps stayed on Opus.",
    )
    save(fig, "lite-share-by-step.png")


if __name__ == "__main__":
    print(
        f"mean opus={MEAN_OPUS:.4f} tr={MEAN_TR:.4f} drop={PCT_DROP}% "
        f"solved opus={SOLVED_OPUS} tr={SOLVED_TR} n_cheaper={N_CHEAPER} hollow={HOLLOW}"
    )
    chart_cost_per_task()
    chart_per_task_cost()
    chart_lite_share()
