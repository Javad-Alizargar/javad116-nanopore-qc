"""Render the traditional Chinese proposal's journal-style preliminary figures."""

from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import matplotlib

matplotlib.use("Agg")

from matplotlib import font_manager
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle
from matplotlib.ticker import LogLocator, LogFormatterMathtext, NullFormatter
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INK = "#1d2428"
MUTED = "#596467"
RULE = "#b8c0c1"
GRID = "#dfe4e4"
WATER = "#eff4f5"
MEMBRANE = "#c6cbcc"
SILICON = "#7c8d8f"
TEAL = "#006c66"
RED = "#a03d33"
BLUE = "#355a7c"
OCHRE = "#8c631f"
PURPLE = "#685d85"
POLICIES = {
    "rules": ("I–V／RMS 規則", SILICON, "s"),
    "psd": ("PSD 邏輯斯", OCHRE, "^"),
    "raw": ("原始電性特徵", PURPLE, "D"),
    "physics": ("物理特徵", BLUE, "o"),
    "guarded": ("物理特徵＋治具檢查", TEAL, "o"),
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def extract_data():
    baseline = HERE.parent / "preliminary"
    results_path = baseline / "results.json"
    lots_path = baseline / "lot_metrics.csv"
    transport_path = ROOT / "nanopore-observability/results/step06/panel_evidence.json"
    results = read_json(results_path)
    transport = read_json(transport_path)["panels"]
    parity = [row for row in transport["B"]["data"]["rows"]
              if row["geometry_index"] == 1 and row["salt_mM"] == 100 and row["command_mV"] > 0]
    powers = {entry["model"]: entry["maximum_raw_pair"]["raw_power"]
              for entry in transport["D"]["data"]["blocks"] if entry["noise_fA"] == 5}
    with lots_path.open(newline="", encoding="utf-8") as handle:
        lots = [row for row in csv.DictReader(handle)
                if row["scenario"] == "shifted" and row["policy"] in ("physics", "guarded")]
    source_files = [results_path, lots_path, transport_path]
    data = {
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest()
                          for path in source_files},
        "transport": {"parity": parity, "oracle_best_at_5_fA": powers,
                      "coverage": results["transport_anchor"]["cases"]},
        "design": results["design"],
        "scenarios": results["scenarios"],
        "shifted_lots": lots,
    }
    assert [row["command_mV"] for row in parity] == [10.0, 25.0, 50.0]
    assert len(lots) == 40 and set(powers) == {"fine_cpc", "reduced"}
    for method in ("physics", "guarded"):
        method_lots = [row for row in lots if row["policy"] == method]
        summary = data["scenarios"]["shifted"]["policies"][method]
        for field in ("reference_fail_n", "false_accept_n"):
            assert sum(int(row[field]) for row in method_lots) == summary[field]
    return data


def font_setup(font_file, temp_path):
    font = TTFont(font_file)
    # Retain glyph IDs through shaping and remove unused font data before instancing.
    plot_text = Path(__file__).read_text(encoding="utf-8") + "−×°⁻⁺ μ₂₀"
    codepoints = set(range(32, 127)) | set(map(ord, plot_text))
    subsetter = subset.Subsetter(options=subset.Options(retain_gids=True))
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)
    weights = (400, 650) if "fvar" in font else (400, 400)
    props = []
    for weight in weights:
        path = temp_path / f"cjk-{weight}.ttf"
        if "fvar" in font:
            instantiateVariableFont(font, {"wght": weight}).save(path)
        else:
            font.save(path)
        font_manager.fontManager.addfont(path)
        props.append(font_manager.FontProperties(fname=path))
    body, bold = props
    matplotlib.rcParams.update({
        "font.family": [body.get_name(), "DejaVu Sans"],
        "axes.edgecolor": INK, "axes.labelcolor": INK, "text.color": INK,
        "axes.linewidth": .65, "axes.spines.top": False, "axes.spines.right": False,
        "xtick.color": INK, "ytick.color": INK, "xtick.direction": "out",
        "ytick.direction": "out", "xtick.major.size": 3.0, "ytick.major.size": 3.0,
        "xtick.major.width": .6, "ytick.major.width": .6, "axes.unicode_minus": False,
        "font.size": 8.1, "xtick.labelsize": 7.6, "ytick.labelsize": 7.6,
        "axes.labelsize": 8.1, "legend.fontsize": 7.15,
        "mathtext.fontset": "stix", "pdf.fonttype": 42, "ps.fonttype": 42,
        "svg.hashsalt": "javad116-proposal-figures-zh-tw-v2", "savefig.facecolor": "white",
    })
    return body, bold


def panel(ax, letter, title, bold):
    ax.text(0, 1.06, letter, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=11.4, color=INK, fontweight="bold")
    ax.text(.073, 1.065, title, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=9.1, fontproperties=bold)


def atext(ax, x, y, value, body, **kwargs):
    return ax.text(x, y, value, transform=ax.transAxes, fontproperties=body, **kwargs)


def schematic(ax, body):
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis("off")
    # Confined liquid reservoirs, Si frame and thin SiN membrane.
    ax.add_patch(Rectangle((.12, .31), .76, .44, facecolor=WATER, edgecolor=RULE, lw=.75))
    for left, right in ((.12, .485), (.515, .88)):
        ax.add_patch(Rectangle((left, .508), right - left, .035, facecolor=MEMBRANE,
                               edgecolor=INK, lw=.5))
    for left in (.12, .735):
        ax.add_patch(Rectangle((left, .398), .145, .11, facecolor=SILICON,
                               edgecolor=INK, lw=.55, hatch="////"))
    ax.plot([.485, .485], [.508, .543], c=RED, lw=1.35)
    ax.plot([.515, .515], [.508, .543], c=RED, lw=1.35)
    ax.annotate("", xy=(.500, .439), xytext=(.500, .605),
                arrowprops={"arrowstyle": "->", "color": TEAL, "linewidth": 1.0, "mutation_scale": 8})
    atext(ax, .543, .575, "離子電流 $I$", body, fontsize=7.7, color=TEAL)
    atext(ax, .54, .454, "孔壁電荷 $\sigma(z)$", body, fontsize=7.3, color=RED)
    atext(ax, .11, .775, "Ag/AgCl", body, fontsize=7.5, color=BLUE)
    atext(ax, .32, .681, "電解液", body, fontsize=7.4, color=MUTED)
    atext(ax, .305, .425, "氮化矽薄膜", body, fontsize=7.4, color=INK)
    atext(ax, .31, .339, "電解液", body, fontsize=7.4, color=MUTED)
    ax.annotate("", xy=(.435, .52), xytext=(.408, .456),
                arrowprops={"arrowstyle": "-", "color": MUTED, "linewidth": .5})
    # Separate electrodes and source/readout path. Geometry is deliberately not to scale.
    ax.plot([.21, .21, .45], [.646, .873, .873], c=BLUE, lw=.8)
    ax.plot([.55, .825, .825, .775], [.873, .873, .359, .359], c=BLUE, lw=.8)
    ax.plot([.21, .235], [.646, .646], c=BLUE, lw=1.8, solid_capstyle="butt")
    ax.plot([.775, .775], [.347, .37], c=BLUE, lw=1.8, solid_capstyle="butt")
    ax.add_patch(Circle((.5, .873), .05, facecolor="white", edgecolor=BLUE, lw=.8))
    atext(ax, .5, .874, "$V$", body, fontsize=8, ha="center", va="center", color=BLUE)
    atext(ax, .995, .450, "矽基板", body, fontsize=7.0, ha="right", va="center")
    ax.annotate("", xy=(.857, .449), xytext=(.904, .449),
                arrowprops={"arrowstyle": "-", "color": INK, "linewidth": .55})
    ax.plot([.12, .88], [.235, .235], c=RULE, lw=.65)
    atext(ax, .12, .184, "短時電性篩檢 → 門檻判定 → 放行／不放行／送複驗", body, fontsize=7.25)
    atext(ax, .12, .128, "保留批次全數另做長時參考試驗，盲化判讀", body, fontsize=7.25)
    atext(ax, .12, .053, "示意圖，未依比例繪製", body, fontsize=6.95, color=MUTED)


def parity_axes(ax, values, body):
    rows = values["parity"]
    commands = [row["command_mV"] for row in rows]
    for prefix, style, marker in (("cpc", "-", "o"), ("reduced", "--", "^")):
        for parity, color in (("even", BLUE), ("odd", RED)):
            magnitude = [abs(row[f"{prefix}_{parity}_contrast_fA"]) for row in rows]
            ax.plot(commands, magnitude, ls=style, marker=marker, lw=1.0,
                    ms=4.2, mfc="white", mew=.85, color=color)
    ax.set(yscale="log", xlim=(5, 55), ylim=(1.3e-4, 31), xticks=[10, 25, 50],
           xlabel="偏壓絕對值（mV）", ylabel="電流差絕對值（fA）")
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1,), numticks=6))
    ax.yaxis.set_major_formatter(LogFormatterMathtext(base=10))
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.grid(axis="y", which="major", color=GRID, linewidth=.55)
    atext(ax, .035, .90, "偶分量", body, color=BLUE, fontsize=7.7)
    atext(ax, .035, .19, "奇分量", body, color=RED, fontsize=7.7)
    ax.axhline(5, c=MUTED, lw=.7, ls=(0, (2, 2)), zorder=-1)
    atext(ax, .95, .78, "假設單次雜訊 5 fA", body, color=MUTED, fontsize=6.9, ha="right")
    handles = [Line2D([], [], c=INK, lw=.85, marker="o", ms=3.6, mfc="white", label="2D 有限體積"),
               Line2D([], [], c=INK, lw=.85, ls="--", marker="^", ms=3.6, mfc="white", label="1D 軸向模型")]
    ax.legend(handles=handles, loc="center left", bbox_to_anchor=(.025, .55), frameon=False,
              fontsize=7.05, handletextpad=.55, handlelength=2.1)


def coverage_axes(ax, values, body):
    labels = ["理想參考", "參考增益 0.75", "孔壁訊號洩入 25%"]
    colors = [TEAL, OCHRE, RED]
    ymax = list(reversed(range(len(labels))))
    for y, case, color in zip(ymax, values["coverage"], colors):
        rate = 100 * case["coverage_rate"]
        low = 100 * case["minimum_lower95"]
        ax.errorbar(rate, y, xerr=[[rate - low], [0]], fmt="o", ms=5.0,
                    color=color, ecolor=color, lw=1.0, capsize=2.8, zorder=4)
        position = (-2, 6) if y == 1 else (7, 0)
        align = {"ha": "center", "va": "bottom"} if y == 1 else {"ha": "left", "va": "center"}
        ax.annotate(f"{rate:.2f}%", (rate, y), xytext=position, textcoords="offset points",
                    **align, color=color, fontsize=8.2, fontweight="bold")
    ax.axvline(95, c=MUTED, ls=(0, (2, 2)), lw=.75)
    atext(ax, .738, .03, "名目 95%", body, ha="right", va="bottom", fontsize=6.9,
          color=MUTED, bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})
    ax.set(xlim=(79.5, 100.3), ylim=(-.6, 2.44), xticks=[80, 85, 90, 95, 100],
           yticks=ymax, yticklabels=labels, xlabel="最小涵蓋率（%）")
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=.55)
    ax.set_axisbelow(True)


def top_rule(fig, title, bold):
    fig.text(.032, .972, title, ha="left", va="top", fontsize=11.6, fontproperties=bold)
    fig.add_artist(Line2D((.032, .983), (.933, .933), color=INK, lw=.85, transform=fig.transFigure))


def figure1(data, body, bold):
    fig = plt.figure(figsize=(7.0, 5.24), facecolor="white")
    top_rule(fig, "量測設計與歸因界限", bold)
    diagram = fig.add_axes((.038, .461, .465, .405))
    parity = fig.add_axes((.574, .482, .398, .384))
    coverage = fig.add_axes((.218, .14, .743, .206))
    panel(diagram, "a", "液槽與參考檢查", bold)
    panel(parity, "b", "奇分量遠低於預設雜訊", bold)
    coverage.text(-.243, 1.17, "c", transform=coverage.transAxes, ha="left", va="bottom",
                  fontsize=11.4, fontweight="bold")
    coverage.text(-.196, 1.18, "參考通道偏差使區間涵蓋率下降", transform=coverage.transAxes,
                  ha="left", va="bottom", fontsize=9.1, fontproperties=bold)
    schematic(diagram, body)
    parity_axes(parity, data["transport"], body)
    coverage_axes(coverage, data["transport"], body)
    fig.text(.032, .042, "b、c 為輸運模擬。c 的短線為最低情境的單側 95% 下限。",
             fontproperties=body, fontsize=7.15, color=MUTED)
    return fig


def whisker(metric, multiplier=1):
    return [[multiplier * (metric["estimate"] - metric["low"])],
            [multiplier * (metric["high"] - metric["estimate"])]]


def plot_cost_risk(ax, scenario, full, body):
    for policy, record in scenario["policies"].items():
        _, color, marker = POLICIES[policy]
        timing = record["mean_minutes"]
        risk = record["false_accept"]
        ax.errorbar(timing["estimate"], 100 * risk["estimate"], xerr=whisker(timing),
                    yerr=whisker(risk, 100), fmt=marker, mfc=color if policy == "guarded" else "white",
                    mec=color, color=color, ecolor=color, mew=1.05, ms=5.25,
                    elinewidth=.8, capsize=2.1, zorder=5 if policy == "guarded" else 4)
    physics = scenario["policies"]["physics"]
    guarded = scenario["policies"]["guarded"]
    measures = ("mean_minutes", "false_accept")
    if all(physics[key] == guarded[key] for key in measures):
        ax.annotate("兩種物理法重疊", (guarded["mean_minutes"]["estimate"],
                                     100 * guarded["false_accept"]["estimate"]),
                    xytext=(13, -9), textcoords="offset points", fontsize=7, fontproperties=body,
                    color=TEAL, ha="left", va="top")
    ax.axvline(full, c=MUTED, ls=(0, (2, 2)), lw=.7, zorder=1)
    ax.set(xlim=(28, 62), ylim=(-.45, 25), xticks=[30, 40, 50, 60], yticks=[0, 5, 10, 15, 20],
           xlabel="平均耗時（分／晶片）", ylabel="誤放行率（%）")
    ax.grid(axis="y", color=GRID, lw=.55)
    ax.set_axisbelow(True)


def lot_pairs(ax, rows, body):
    pairs = {}
    for row in rows:
        pairs.setdefault(row["lot"], {})[row["policy"]] = row
    unique = {}
    for lot, pair in pairs.items():
        before, after = pair["physics"], pair["guarded"]
        assert before["reference_fail_n"] == after["reference_fail_n"]
        x, y = (100 * float(row["false_accept"]) for row in (before, after))
        unique.setdefault((x, y), []).append((lot, before, after))
    ax.plot([0, 36], [0, 36], c=RULE, ls=(0, (2, 2)), lw=.8, zorder=0)
    for (before, after), values in unique.items():
        count = len(values)
        ax.scatter(before, after, s=22 if count == 1 else 52,
                   c=TEAL if after < before else "white", edgecolors=TEAL, linewidths=.85, zorder=5)
        if count > 1:
            ax.annotate(f"{count} 批", (before, after), xytext=(6, 4), textcoords="offset points",
                        ha="left", va="bottom", fontproperties=body, fontsize=7.0)
        elif after == max(y for _, y in unique):
            row = values[0][2]
            ax.annotate(f"{row['false_accept_n']}/{row['reference_fail_n']}", (before, after),
                        xytext=(5, 6), textcoords="offset points", fontsize=7.1, color=TEAL)
    ax.set(xlim=(-1.9, 37), ylim=(-1.9, 37), xticks=[0, 10, 20, 30], yticks=[0, 10, 20, 30],
           xlabel="未做治具檢查的誤放行率（%）", ylabel="加做檢查後（%）")
    ax.grid(axis="y", color=GRID, lw=.55)
    ax.set_axisbelow(True)


def paired_effect(ax, scenario, body):
    for name in ("psd", "physics"):
        record = scenario["paired_guarded_minus_comparator"][name]
        timing = record["mean_minutes"]
        risk = record["false_accept"]
        _, color, marker = POLICIES[name]
        point = timing["estimate"], 100 * risk["estimate"]
        ax.errorbar(*point, xerr=whisker(timing), yerr=whisker(risk, 100), fmt=marker,
                    mfc="white", mec=color, color=color, ecolor=color, mew=1.15, ms=5.6,
                    elinewidth=.85, capsize=2.2, zorder=4)
        tag = "相較於 PSD" if name == "psd" else "相較於未做檢查"
        offset = (-8, 8) if name == "psd" else (10, 8)
        ax.annotate(tag, point, xytext=offset, textcoords="offset points", fontsize=7.25,
                    fontproperties=body, color=color, ha="right" if name == "psd" else "left")
    ax.axhline(0, color=MUTED, ls=(0, (2, 2)), lw=.8)
    ax.axvline(0, color=MUTED, ls=(0, (2, 2)), lw=.8)
    ax.set(xlim=(-2, 20), ylim=(-8.4, 2), xticks=[0, 5, 10, 15, 20], yticks=[-8, -6, -4, -2, 0, 2],
           xlabel="平均耗時差（分／晶片）", ylabel="誤放行率差（百分點）")
    ax.grid(axis="y", color=GRID, lw=.55)
    ax.set_axisbelow(True)


def figure2(data, body, bold):
    fig = plt.figure(figsize=(7.0, 5.75), facecolor="white")
    top_rule(fig, "跨批次篩檢的誤放行與複驗耗時", bold)
    left, right, width, height = .111, .589, .384, .29
    axes = [fig.add_axes((x, y, width, height)) for y in (.56, .127) for x in (left, right)]
    for ax, letter, title in zip(axes, "abcd", ("未加治具偏移", "加入治具偏移", "偏移情境的批次配對", "檢查後的配對差異")):
        panel(ax, letter, title, bold)
    for axis, name in zip(axes[:2], ("nominal", "shifted")):
        plot_cost_risk(axis, data["scenarios"][name], data["design"]["assumed_full_test_minutes"], body)
    lot_pairs(axes[2], data["shifted_lots"], body)
    paired_effect(axes[3], data["scenarios"]["shifted"], body)
    handles = [Line2D([], [], marker=marker, ls="none", mfc=color if key == "guarded" else "white",
                      mec=color, c=color, markersize=4.6, label=label)
               for key, (label, color, marker) in POLICIES.items()]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(.515, .926), ncol=5,
               columnspacing=1.1, handletextpad=.35, borderaxespad=0, frameon=False)
    fig.text(.032, .027, "模擬結果。鬚線為整批重抽樣區間。a、b 的直虛線為全數做參考測試的耗時。",
             fontproperties=body, color=MUTED, fontsize=7.15)
    return fig


def render(fig, target):
    fig.savefig(target.with_suffix(".png"), dpi=320)
    fig.savefig(target.with_suffix(".svg"), metadata={"Date": None})
    timestamp = datetime(2026, 12, 4, tzinfo=timezone.utc)
    fig.savefig(target.with_suffix(".pdf"), metadata={"CreationDate": timestamp, "ModDate": timestamp})
    plt.close(fig)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-data", action="store_true", help="Rebuild input from the workspace source evidence.")
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--font-file", type=Path, default=Path("C:/Windows/Fonts/NotoSansTC-VF.ttf"))
    args = parser.parse_args()
    data_path = HERE / "figure_data.json"
    if args.refresh_data:
        data = extract_data()
        data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        data = read_json(data_path)
    args.output.mkdir(exist_ok=True, parents=True)
    # FreeType may keep font handles open until shutdown on Windows.
    with tempfile.TemporaryDirectory(prefix="javad116-font-", ignore_cleanup_errors=True) as directory:
        body, bold = font_setup(args.font_file, Path(directory))
        render(figure1(data, body, bold), args.output / "figure1")
        render(figure2(data, body, bold), args.output / "figure2")


if __name__ == "__main__":
    main()
