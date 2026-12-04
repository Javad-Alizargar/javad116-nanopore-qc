"""Render Figure 1 of the FY116 CM03 proposal from frozen simulation evidence."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from statistics import NormalDist
from tempfile import TemporaryDirectory

import matplotlib

matplotlib.use("Agg")

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from matplotlib import font_manager, pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle
from matplotlib.ticker import LogFormatterMathtext, LogLocator, NullFormatter
import numpy as np


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INK = "#182426"
MUTED = "#566365"
RULE = "#abb9b9"
GRID = "#e1e8e7"
WATER = "#ecf3f4"
BLUE = "#264f78"
TEAL = "#00746c"
RED = "#a14037"
GOLD = "#9a6622"
ALPHA = 0.05
POWER_TARGET = 0.8
EVALUATED_SD_FA = 5.0
NORMAL = NormalDist()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def extract_snapshot():
    transport_file = ROOT / "nanopore-observability/results/step06/panel_evidence.json"
    coverage_file = HERE.parent / "preliminary" / "results.json"
    transport = read_json(transport_file)["panels"]
    coverage = read_json(coverage_file)["transport_anchor"]["cases"]
    parity = [row for row in transport["B"]["data"]["rows"]
              if row["geometry_index"] == 1 and row["salt_mM"] == 100 and row["command_mV"] > 0]
    blocks = [entry for entry in transport["D"]["data"]["blocks"] if entry["noise_fA"] == EVALUATED_SD_FA]
    assert [row["command_mV"] for row in parity] == [10.0, 25.0, 50.0]
    assert {entry["model"] for entry in blocks} == {"fine_cpc", "reduced"}
    assert len(coverage) == 3 and all(row["coverage_cells_minimized"] == 42 for row in coverage)
    oracle = {entry["model"]: {"pairs": entry["pairs"], **entry["maximum_raw_pair"]} for entry in blocks}
    for entry in oracle.values():
        assert entry["rho"] == 0 and entry["pairs"] == 20
        assert isclose(power(EVALUATED_SD_FA, entry["raw_difference_norm_fA"]), entry["raw_power"], abs_tol=1e-12)
        assert isclose(sd_for_power(entry["raw_difference_norm_fA"]), entry["terminal_sd_ceiling_fA"], abs_tol=1e-12)
    return {
        "source_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
                          for p in (transport_file, coverage_file)},
        "parity": parity,
        "oracle": oracle,
        "coverage": coverage,
        "oracle_definition": "Maximum over 20 specified Gaussian pairs per model at a common independent terminal noise standard deviation, known means, and size 0.05. The paired reference and even means coincide.",
        "panel_c_formula": "Phi(Phi^-1(0.05) + norm(delta I)/sigma)",
    }


def power(sd, difference):
    return NORMAL.cdf(NORMAL.inv_cdf(ALPHA) + difference / sd)


def sd_for_power(difference):
    return difference / (NORMAL.inv_cdf(POWER_TARGET) - NORMAL.inv_cdf(ALPHA))


def setup_font(font_path, directory):
    font = TTFont(font_path)
    source = Path(__file__).read_text(encoding="utf-8") + " μ₂₀−σ·⁻⁺"
    subsetter = subset.Subsetter(options=subset.Options(retain_gids=True))
    subsetter.populate(unicodes=set(range(32, 127)) | set(map(ord, source)))
    subsetter.subset(font)
    weights = (400, 650) if "fvar" in font else (400, 400)
    props = []
    for weight in weights:
        path = directory / f"cjk-{weight}.ttf"
        if "fvar" in font:
            instantiateVariableFont(font, {"wght": weight}).save(path)
        else:
            font.save(path)
        font_manager.fontManager.addfont(path)
        props.append(font_manager.FontProperties(fname=path))
    body, bold = props
    matplotlib.rcParams.update({
        "font.family": [body.get_name(), "DejaVu Sans"], "font.size": 8.1,
        "axes.edgecolor": INK, "axes.labelcolor": INK, "text.color": INK,
        "axes.linewidth": .65, "axes.spines.top": False, "axes.spines.right": False,
        "axes.labelsize": 8.1, "axes.unicode_minus": False, "axes.axisbelow": True,
        "xtick.labelsize": 7.7, "ytick.labelsize": 7.7, "xtick.color": INK, "ytick.color": INK,
        "xtick.direction": "out", "ytick.direction": "out", "xtick.major.size": 3,
        "ytick.major.size": 3, "xtick.major.width": .6, "ytick.major.width": .6,
        "mathtext.fontset": "stix", "pdf.fonttype": 42, "ps.fonttype": 42,
        "svg.hashsalt": "javad116-cm03-figure1-v3", "savefig.facecolor": "white",
    })
    return body, bold


def panel_title(ax, label, title, bold):
    ax.text(-.06, 1.075, label, transform=ax.transAxes, fontsize=11.5,
            color=INK, fontweight="bold", ha="left", va="baseline")
    ax.text(.043, 1.08, title, transform=ax.transAxes, fontsize=9.35,
            fontproperties=bold, ha="left", va="baseline")


def draw_schematic(ax, body, bold):
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis("off")
    ax.add_patch(Rectangle((.04, .35), .92, .42, facecolor=WATER, edgecolor=RULE, lw=.7))
    for left, right in ((.04, .477), (.523, .96)):
        ax.add_patch(Rectangle((left, .525), right-left, .041, facecolor="#c6d1d1", edgecolor=INK, lw=.52))
    for left in (.04, .83):
        ax.add_patch(Rectangle((left, .434), .13, .091, facecolor="#869496", edgecolor=INK, lw=.53,
                               hatch="////"))
    for x in (.477, .523):
        ax.plot([x, x], [.526, .566], c=RED, lw=1.35)
    ax.plot([.15, .15, .457], [.659, .891, .891], c=BLUE, lw=.81)
    ax.plot([.543, .855, .855, .793], [.891, .891, .393, .393], c=BLUE, lw=.81)
    ax.plot([.15, .179], [.659, .659], c=BLUE, lw=1.8)
    ax.plot([.793, .793], [.381, .405], c=BLUE, lw=1.8)
    ax.add_patch(Circle((.5, .89), .046, facecolor="white", edgecolor=BLUE, lw=.8))
    ax.text(.5, .891, "$V$", fontsize=8, ha="center", va="center", color=BLUE)
    ax.annotate("", xy=(.50, .461), xytext=(.50, .65),
                arrowprops={"arrowstyle": "->", "color": TEAL, "linewidth": 1.1, "mutation_scale": 9})
    ax.annotate("", xy=(.363, .544), xytext=(.341, .477),
                arrowprops={"arrowstyle": "-", "color": MUTED, "linewidth": .5})
    ax.text(.062, .796, "Ag/AgCl", fontproperties=body, fontsize=7.5, color=BLUE)
    ax.text(.25, .682, "電解液", fontproperties=body, fontsize=7.4, color=MUTED)
    ax.text(.566, .635, "離子電流 $I$", fontproperties=body, fontsize=7.6, color=TEAL)
    ax.text(.204, .437, "氮化矽薄膜", fontproperties=body, fontsize=7.4)
    ax.text(.56, .478, "孔壁電荷 $\sigma(z)$", fontproperties=body, fontsize=7.35, color=RED)
    ax.plot([.04, .96], [.275, .275], c=RULE, lw=.65)
    ax.text(.04, .198, "短測→門檻判定→放行／不放行／送複驗", fontproperties=bold, fontsize=7.65)
    ax.text(.04, .108, "保留批次全數另做長時試驗及盲化判讀", fontproperties=body, fontsize=7.45)
    ax.text(.04, .025, "液槽示意圖未依比例繪製", fontproperties=body, fontsize=6.95, color=MUTED)


def draw_parity(ax, rows, body):
    commands = [row["command_mV"] for row in rows]
    ax.axhline(EVALUATED_SD_FA, c=MUTED, lw=.75, ls=(0, (2, 2)))
    for solver, linestyle, marker in (("cpc", "-", "o"), ("reduced", "--", "^")):
        for parity, color in (("even", BLUE), ("odd", RED)):
            values = [abs(row[f"{solver}_{parity}_contrast_fA"]) for row in rows]
            ax.plot(commands, values, c=color, linestyle=linestyle, marker=marker,
                    lw=1.13, ms=4.2, mfc="white", mew=.85)
    ax.set(yscale="log", xlim=(5, 55), ylim=(1.35e-4, 30),
           xticks=[10, 25, 50], xlabel="偏壓絕對值（mV）", ylabel="電流差絕對值（fA）")
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1,), numticks=6))
    ax.yaxis.set_major_formatter(LogFormatterMathtext(base=10))
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.grid(axis="y", which="major", color=GRID, lw=.55)
    ax.text(.055, .91, "偶分量", transform=ax.transAxes, fontproperties=body, color=BLUE, fontsize=8)
    ax.text(.055, .235, "奇分量", transform=ax.transAxes, fontproperties=body, color=RED, fontsize=8)
    ax.text(.955, .795, "假設雜訊 5 fA", transform=ax.transAxes, fontproperties=body,
            ha="right", va="top", color=MUTED, fontsize=7)
    handles = [Line2D([], [], c=INK, lw=.85, marker="o", ms=3.6, mfc="white", label="二維有限體積"),
               Line2D([], [], c=INK, lw=.85, ls="--", marker="^", ms=3.6, mfc="white", label="一維軸向模型")]
    ax.legend(handles=handles, loc="center left", bbox_to_anchor=(.035, .52), frameon=False,
              fontsize=7.05, handletextpad=.55, handlelength=2)


def draw_power(ax, oracle, body, bold):
    x = np.geomspace(.009, 8, 240)
    ax.axhline(100 * POWER_TARGET, c=GRID, lw=.8, ls=(0, (3, 2)))
    ax.axhline(100 * ALPHA, c=MUTED, lw=.65, ls=(0, (2, 2)))
    for model, color, marker, style in (("fine_cpc", BLUE, "o", "-"), ("reduced", TEAL, "^", "--")):
        d = oracle[model]["raw_difference_norm_fA"]
        ax.plot(x, [100 * power(sd, d) for sd in x], color=color, linestyle=style, lw=1.29)
        ax.plot(sd_for_power(d), 100 * POWER_TARGET, marker=marker, ms=4, mfc="white", mew=.9, c=color)
        ax.plot(EVALUATED_SD_FA, 100 * power(EVALUATED_SD_FA, d), marker=marker, ms=4, mfc="white", mew=.9, c=color)
    ax.set(xscale="log", xlim=(.009, 8), ylim=(0, 105), xticks=[.01, .1, 1, 5],
           xticklabels=["0.01", "0.1", "1", "5"], yticks=[0, 20, 40, 60, 80, 100],
           xlabel="單次電流雜訊標準差（fA）", ylabel="最高理論檢定力（%）")
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.grid(axis="y", color=GRID, lw=.5)
    ax.annotate("達 80% 最寬容條件\n0.0203 fA", xy=(.0203, 80), xytext=(.043, 89),
                fontproperties=bold, fontsize=7.4, color=INK, ha="left", va="top",
                arrowprops={"arrowstyle": "-", "color": MUTED, "linewidth": .55})
    ax.annotate("5 fA 時 5.08%–5.11%", xy=(5, 5.11), xytext=(.90, 23),
                fontproperties=bold, fontsize=7.2, ha="center", va="bottom",
                arrowprops={"arrowstyle": "-", "color": MUTED, "linewidth": .55})
    handles = [Line2D([], [], c=BLUE, lw=1.15, label="二維"),
               Line2D([], [], c=TEAL, lw=1.15, ls="--", label="一維")]
    ax.legend(handles=handles, loc="center right", bbox_to_anchor=(.99, .595), frameon=False,
              fontsize=7.05, borderaxespad=.24, handletextpad=.5)


def draw_coverage(ax, cases, body, bold):
    labels = ["理想參考", "增益 0.75", "訊號洩入 25%"]
    for i, (case, color) in enumerate(zip(cases, (TEAL, GOLD, RED))):
        estimate = 100 * case["coverage_rate"]
        lower = 100 * case["minimum_lower95"]
        ax.errorbar(i, estimate, yerr=[[estimate - lower], [0]], color=color,
                    lw=1.15, capsize=3.2, ms=5.4, fmt="o", zorder=4)
        offset, ha, va = ((8, 0), "left", "center") if i == 1 else ((0, 6), "center", "bottom")
        ax.annotate(f"{estimate:.2f}", (i, estimate), xytext=offset, textcoords="offset points",
                    fontproperties=bold, fontsize=8.3, color=color, ha=ha, va=va)
    ax.axhline(95, c=MUTED, ls=(0, (2, 2)), lw=.75)
    ax.text(.97, .724, "名目 95%", transform=ax.transAxes, ha="right", va="top",
            fontproperties=body, fontsize=6.95, color=MUTED,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.0})
    ax.set(xlim=(-.5, 2.53), ylim=(78, 101), xticks=range(3), xticklabels=labels,
           yticks=[80, 85, 90, 95, 100], ylabel="最低涵蓋率（%）")
    ax.grid(axis="y", color=GRID, lw=.55)
    ax.tick_params(axis="x", length=0, pad=5)


def make_figure(data, body, bold):
    fig = plt.figure(figsize=(7.0, 5.25), facecolor="white")
    area = (.392, .300)
    left, right = .104, .587
    upper, lower = .602, .136
    diagram = fig.add_axes((left, upper, *area))
    parity = fig.add_axes((right, upper, *area))
    oracle = fig.add_axes((left, lower, *area))
    coverage = fig.add_axes((right, lower, *area))
    for ax, letter, title in ((diagram, "a", "短測與獨立參考試驗"),
                              (parity, "b", "奇分量低於假設雜訊"),
                              (oracle, "c", "歸因所需的電流精度"),
                              (coverage, "d", "參考偏差降低涵蓋率")):
        panel_title(ax, letter, title, bold)
    draw_schematic(diagram, body, bold)
    draw_parity(parity, data["parity"], body)
    draw_power(oracle, data["oracle"], body, bold)
    draw_coverage(coverage, data["coverage"], body, bold)
    fig.text(.074, .036, "b–d 為輸運模擬。c 的顯著水準為 5%。d 的短線為最低情境之單側 95% 下限。",
             fontproperties=body, fontsize=7.1, color=MUTED)
    return fig


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-data", action="store_true", help="Refresh the snapshot from the source workspace.")
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--font-file", type=Path, default=Path("C:/Windows/Fonts/NotoSansTC-VF.ttf"))
    args = parser.parse_args()
    snapshot = HERE / "figure1_data.json"
    if args.refresh_data:
        snapshot.write_text(json.dumps(extract_snapshot(), ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    data = read_json(snapshot)
    args.output.mkdir(parents=True, exist_ok=True)
    timestamp = datetime(2026, 12, 4, tzinfo=timezone.utc)
    with TemporaryDirectory(prefix="javad116-figure1-font-", ignore_cleanup_errors=True) as directory:
        body, bold = setup_font(args.font_file, Path(directory))
        fig = make_figure(data, body, bold)
        fig.savefig(args.output / "figure1.png", dpi=320)
        fig.savefig(args.output / "figure1.svg", metadata={"Date": None})
        fig.savefig(args.output / "figure1.pdf", metadata={"CreationDate": timestamp, "ModDate": timestamp})
        plt.close(fig)


if __name__ == "__main__":
    main()
