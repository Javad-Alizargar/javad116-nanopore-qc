"""Reproduce the synthetic FY116 nanopore chip qualification benchmark and figures."""

import argparse
import csv
import json
import platform
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
import numpy as np
import scipy
from scipy.special import expit
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler


HERE = Path(__file__).resolve().parent
SEED = 1162027
N_PER_LOT = 48
N_BOOTSTRAP = 3000
FULL_MINUTES = 60.0
RISK_TARGET = (0.05, 0.08)
POLICIES = {
    "rules": ("I–V / RMS rules", 3.0),
    "psd": ("PSD logistic", 3.0),
    "raw": ("Raw electrical", 5.0),
    "physics": ("Physics features", 5.0),
    "guarded": ("Physics + shift check", 5.0),
}
SCENARIOS = {"nominal": "New lots", "shifted": "Adverse fixture shift"}
METRICS = ["false_accept", "false_reject", "confirm_fraction", "direct_pass_fraction", "mean_minutes"]
INK, MUTED, GRID = "#172b43", "#556b81", "#dfe6ed"
BLUE, TEAL, AMBER, RED = "#397bb1", "#118274", "#d68b31", "#b95351"


def simulate(rng, prefix, lots, shifted=False):
    """Generate paired short features and independent reference-test innovations.

    The simulator is a decision stress test with assumed parameters. It combines
    a cylindrical ionic conductance model, access resistance, and phenomenological
    nuisance and stability processes. It is neither a PNP solve nor chip data.
    """
    norm = lambda sd=1: rng.normal(0, sd, (lots, N_PER_LOT))
    lot = lambda sd: rng.normal(0, sd, (lots, 1))
    radius = np.exp(np.log(6.0) + lot(0.09) + norm(0.20))
    film = np.clip(24.0 + lot(2.0) + norm(3.0), 12.0, 38.0)
    surface = np.exp(-0.62 + lot(0.25) + norm(0.45))
    wetting = lot(0.52) + norm() + (0.17 if shifted else 0)
    aging = lot(0.50) + norm() + 0.24 * wetting
    fixture = lot(0.40) + norm(0.24)
    if shifted:
        affected_lot = rng.random((lots, 1)) < 0.70
        fixture += affected_lot * rng.choice([-1.0, 1.0], (lots, 1)) * rng.uniform(1.1, 2.3, (lots, 1))

    # R = L/(sigma*pi*r^2) + 1/(2*sigma*r). With nm input, G is in nS.
    geom = 1 / (film / (np.pi * radius**2) + 1 / (2 * radius))
    loss = 1 - 0.19 * expit(1.6 * (wetting - 0.7))
    high = np.clip(11.0 * geom * loss + surface + 0.60 * fixture + norm(0.75), 1.0, None)
    low = np.clip(1.35 * geom * loss + surface + 0.55 * fixture + norm(0.36), 0.18, None)
    log_flicker = -0.46 + 0.66 * wetting + 0.22 * aging + 0.32 * fixture + norm(0.44)
    log_white = -0.23 + 0.64 * fixture + norm(0.32)
    log_rms = 0.5 * np.logaddexp(log_flicker, log_white) + norm(0.12)
    capacitance = 8.5 + 1.12 * fixture + norm(0.75)
    blank_drift = 0.54 * fixture + norm(0.20)
    early_device_drift = high * (0.003 + 0.025 * np.logaddexp(0, aging) + norm(0.012))
    # In shift, a measured blank only partly captures chip-to-fixture coupling.
    coupling = 0.34 * fixture if shifted else 0.08 * fixture
    raw_drift = early_device_drift + blank_drift + coupling + norm(0.31)
    rectification = 0.16 * np.tanh(0.72 * wetting) + 0.025 * fixture + norm(0.043)

    # Reference data use independent observation noise. Early and late measurements
    # share latent device state, as required for there to be a predictive question.
    reference_drift = 0.029 + 0.054 * np.logaddexp(0, aging) + norm(0.018)
    interruptions = rng.poisson(np.exp(np.clip(-1.07 + 0.82 * wetting + 0.12 * aging, -3, 2.4)))
    fail = (reference_drift >= 0.095) | (interruptions >= 2)

    bulk = np.clip((high - low) / (11.0 - 1.35), 0.12, None)
    excess = (11.0 * low - 1.35 * high) / (11.0 - 1.35)
    blocks = {
        "rules": [-np.log(high), log_rms],
        "psd": [log_flicker, log_white, log_rms],
        "raw": [np.log(high), np.log(low), log_flicker, log_white,
                log_rms, raw_drift, blank_drift, rectification, capacitance],
        "physics": [np.log(bulk), excess / high, log_flicker, log_white, log_rms,
                    (raw_drift - blank_drift) / high, rectification, capacitance],
        "fixture": [blank_drift, capacitance, log_white],
    }
    return {
        **{key: np.column_stack([x.ravel() for x in values]) for key, values in blocks.items()},
        "lot": np.repeat([f"{prefix}{i+1:02d}" for i in range(lots)], N_PER_LOT),
        "chip": np.tile(np.arange(1, 1 + N_PER_LOT), lots),
        "reference_fail": fail.ravel(),
        "reference_drift": reference_drift.ravel(),
        "reference_interruptions": interruptions.ravel(),
    }


def risk_score(train, other, method):
    scaler = StandardScaler().fit(train[method])
    values = scaler.transform(other[method])
    if method == "rules":
        return np.max(values, axis=1)
    model = LogisticRegression(C=1.0, max_iter=250, random_state=SEED)
    model.fit(scaler.transform(train[method]), train["reference_fail"])
    return model.predict_proba(values)[:, 1]


def fixture_distance(train, other):
    center = np.median(train["fixture"], axis=0)
    spread = 1.4826 * np.median(np.abs(train["fixture"] - center), axis=0)
    return np.max(np.abs(other["fixture"] - center) / spread, axis=1)


def actions(score, thresholds, allowed):
    lo, hi = thresholds
    return np.where(allowed & (score < lo), "pass", np.where(allowed & (score > hi), "reject", "confirm"))


def calibrate(score, fail, allowed):
    # Choose the largest direct-decision count meeting both observed error limits.
    # Compare all score breakpoints. The limits during tuning are not guarantees.
    bounds = np.r_[-np.inf, np.unique(score), np.inf]
    low_counts, high_counts = [], []
    for bound in bounds:
        accepted = allowed & (score < bound)
        rejected = allowed & (score > bound)
        low_counts.append(accepted.sum() if accepted[fail].mean() <= RISK_TARGET[0] else -1)
        high_counts.append(rejected.sum() if rejected[~fail].mean() <= RISK_TARGET[1] else -1)
    best = (-1, 0, len(bounds) - 1)
    for lo, pass_n in enumerate(low_counts):
        if pass_n < 0:
            continue
        hi = lo + int(np.argmax(high_counts[lo:]))
        if high_counts[hi] >= 0 and pass_n + high_counts[hi] > best[0]:
            best = (pass_n + high_counts[hi], lo, hi)
    return float(bounds[best[1]]), float(bounds[best[2]])


def contingency(fail, decision):
    return np.array([
        len(fail), fail.sum(), (~fail).sum(), np.sum(fail & (decision == "pass")),
        np.sum(~fail & (decision == "reject")), np.sum(decision == "confirm"),
        np.sum(decision == "pass"),
    ], dtype=float)


def safe_divide(num, denom):
    return np.divide(num, denom, out=np.full_like(num, np.nan), where=denom != 0)


def compute_metrics(counts, short_minutes):
    n, fail, good, fa, fr, confirm, passed = np.moveaxis(counts, -1, 0)
    fraction = safe_divide(confirm, n)
    return np.stack([safe_divide(fa, fail), safe_divide(fr, good), fraction,
                     safe_divide(passed, n), short_minutes + FULL_MINUTES * fraction], axis=-1)


def with_ci(estimate, bootstrap):
    interval = np.nanquantile(bootstrap, [0.025, 0.975], axis=0)
    return {metric: {"estimate": float(value), "low": float(interval[0, i]), "high": float(interval[1, i])}
            for i, (metric, value) in enumerate(zip(METRICS, estimate))}


def clean_float(value):
    return float(value) if np.isfinite(value) else None


def evaluate(train, cal, cohorts, rng):
    summary, lot_records, device_records, bootstrapped = {}, [], [], {}
    guard_limit = float(np.quantile(fixture_distance(train, train), 0.99))
    thresholds = {}
    for policy in POLICIES:
        method = "physics" if policy == "guarded" else policy
        score = risk_score(train, cal, method)
        allowed = fixture_distance(train, cal) <= guard_limit if policy == "guarded" else np.ones(len(score), dtype=bool)
        limits = calibrate(score, cal["reference_fail"], allowed)
        counts = contingency(cal["reference_fail"], actions(score, limits, allowed))
        thresholds[policy] = {"pass_below": clean_float(limits[0]), "reject_above": clean_float(limits[1]),
                              "calibration_false_accept": float(counts[3] / counts[1]),
                              "calibration_false_reject": float(counts[4] / counts[2]),
                              "limits": limits}

    for scenario, values in cohorts.items():
        lots = np.unique(values["lot"])
        fail = values["reference_fail"]
        distance = fixture_distance(train, values)
        # The same lot resamples are used for all methods to preserve pairing.
        sampled = rng.integers(0, len(lots), (N_BOOTSTRAP, len(lots)))
        indices = [values["lot"] == key for key in lots]
        stats = {}
        for policy, (_, short_minutes) in POLICIES.items():
            method = "physics" if policy == "guarded" else policy
            allowed = distance <= guard_limit if policy == "guarded" else np.ones(len(fail), dtype=bool)
            score = risk_score(train, values, method)
            decision = actions(score, thresholds[policy]["limits"], allowed)
            rows = np.stack([contingency(fail[index], decision[index]) for index in indices])
            counts = rows.sum(axis=0)
            resamples = compute_metrics(rows[sampled].sum(axis=1), short_minutes)
            bootstrapped[scenario, policy] = resamples
            stats[policy] = {"n": len(fail), "reference_fail_n": int(counts[1]),
                             "false_accept_n": int(counts[3]), "false_reject_n": int(counts[4]),
                             "confirm_n": int(counts[5]), "direct_pass_n": int(counts[6]),
                             "shift_flag_fraction": float((~allowed).mean()),
                             **with_ci(compute_metrics(counts, short_minutes), resamples)}
            for key, row in zip(lots, rows):
                result = [clean_float(x) for x in compute_metrics(row, short_minutes)]
                lot_records.append({"scenario": scenario, "lot": key, "policy": policy, "n": int(row[0]),
                                    "reference_fail_n": int(row[1]), "false_accept_n": int(row[3]),
                                    **dict(zip(METRICS, result))})
            for i, outcome in enumerate(decision):
                device_records.append({"scenario": scenario, "lot": values["lot"][i], "chip": int(values["chip"][i]),
                                       "policy": policy, "reference_fail": int(fail[i]),
                                       "reference_relative_drift": values["reference_drift"][i],
                                       "reference_interruptions": int(values["reference_interruptions"][i]),
                                       "score": score[i], "action": outcome,
                                       "fixture_shift_flag": int(distance[i] > guard_limit)})
        compared = {}
        for left, right in [("guarded", "rules"), ("guarded", "psd"), ("guarded", "raw"),
                            ("guarded", "physics"), ("physics", "raw")]:
            delta = np.array([stats[left][m]["estimate"] - stats[right][m]["estimate"] for m in METRICS])
            bootstrap_delta = bootstrapped[scenario, left] - bootstrapped[scenario, right]
            compared[left, right] = with_ci(delta, bootstrap_delta)
        summary[scenario] = {"lots": len(lots), "chips": len(fail), "reference_fail_n": int(fail.sum()),
                             "policies": stats,
                             "paired_guarded_minus_comparator": {right: item for (left, right), item in compared.items() if left == "guarded"},
                             "paired_physics_minus_raw": compared["physics", "raw"]}
    thresholds_match = thresholds["guarded"]["limits"] == thresholds["physics"]["limits"]
    for row in thresholds.values():
        del row["limits"]
    return summary, thresholds, thresholds_match, guard_limit, lot_records, device_records


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def panel(ax, letter, title):
    ax.set_title(f"{letter}   {title}", loc="left", fontweight="semibold", fontsize=10, color=INK, pad=9)


def box(ax, x, y, width, height, text, background, foreground=INK, size=7.6):
    ax.add_patch(FancyBboxPatch((x, y), width, height, boxstyle="round,pad=0.012,rounding_size=0.013",
                              facecolor=background, edgecolor="none", transform=ax.transAxes))
    ax.text(x + width / 2, y + height / 2, text, ha="center", va="center", fontsize=size,
            color=foreground, transform=ax.transAxes)


def arrow(ax, x1, y1, x2, y2, color=MUTED):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), transform=ax.transAxes,
                                arrowstyle="-|>", mutation_scale=10, lw=1.0, color=color))


def save_figure(fig, target, name):
    fig.savefig(target / f"{name}.png", dpi=300, facecolor="white")
    fig.savefig(target / f"{name}.svg", facecolor="white", metadata={"Date": None})
    plt.close(fig)


def figure_one(target, anchor):
    fig = plt.figure(figsize=(7.2, 4.65))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 0.86], left=0.08, right=0.965, bottom=0.16,
                          top=0.86, wspace=0.20, hspace=0.60)
    ax = fig.add_subplot(gs[0, 0]); ax.set_axis_off()
    panel(ax, "A", "Electrical test fixture")
    ax.add_patch(Rectangle((0.08, 0.13), 0.72, 0.66, color="#e6f3fb", transform=ax.transAxes))
    for left, width in [(0.08, 0.324), (0.477, 0.323)]:
        ax.add_patch(Rectangle((left, 0.418), width, 0.087, color=INK, transform=ax.transAxes))
    ax.plot([0.17, 0.17, 0.87], [0.64, 0.87, 0.87], color=AMBER, lw=2, transform=ax.transAxes)
    ax.plot([0.17, 0.17, 0.87], [0.23, 0.07, 0.07], color=AMBER, lw=2, transform=ax.transAxes)
    ax.plot([0.87, 0.87], [0.52, 0.87], color=AMBER, lw=1.4, transform=ax.transAxes)
    ax.plot([0.87, 0.87], [0.07, 0.39], color=AMBER, lw=1.4, transform=ax.transAxes)
    box(ax, 0.806, 0.395, 0.128, 0.12, "I–V", "#f9e8c6", size=8.6)
    ax.text(0.345, 0.66, "Electrolyte", fontsize=8.2, color=MUTED, transform=ax.transAxes)
    ax.text(0.54, 0.52, "SiN membrane", fontsize=7.9, color=INK, transform=ax.transAxes)
    ax.text(0.50, 0.29, "Solid-state nanopore", fontsize=7.9, color=INK, transform=ax.transAxes)
    arrow(ax, 0.51, 0.333, 0.449, 0.447)
    arrow(ax, 0.439, 0.588, 0.439, 0.347, TEAL)

    ax = fig.add_subplot(gs[0, 1]); ax.set_axis_off()
    panel(ax, "B", "Test and decision workflow")
    box(ax, 0.05, 0.78, 0.90, 0.13, "Traceable chips and fixture reference", "#e7eef5")
    arrow(ax, 0.5, 0.78, 0.5, 0.70)
    box(ax, 0.05, 0.57, 0.90, 0.13, "Brief I–V, noise and short-term drift", "#e1f2f7")
    arrow(ax, 0.5, 0.57, 0.5, 0.50)
    box(ax, 0.05, 0.37, 0.90, 0.13, "Predict stability and check fixture shift", "#dff1ed")
    for x in (0.17, 0.50, 0.83):
        arrow(ax, 0.5, 0.365, x, 0.28)
    for x, label, fill in [(0.05, "Pass", "#cde9df"), (0.38, "Confirm", "#f6e6c5"), (0.71, "Reject", "#f2dfdf")]:
        box(ax, x, 0.15, 0.24, 0.12, label, fill)
    ax.text(0.50, 0.023, "Long stability test for deferred chips", ha="center", fontsize=7.6,
            color=MUTED, transform=ax.transAxes)
    arrow(ax, 0.50, 0.15, 0.50, 0.075)

    ax = fig.add_subplot(gs[1, :]); panel(ax, "C", "Wall-charge inference depends on the reference measurement")
    xs = np.arange(3)
    rates = 100 * np.array([r["coverage_rate"] for r in anchor["cases"]])
    ax.scatter(xs, rates, c=[TEAL, BLUE, AMBER], s=30, zorder=4)
    ax.axhline(95, color=MUTED, lw=1, ls="--", zorder=2)
    for x, rate in zip(xs, rates):
        label_y = rate - 2.15 if x == 1 else rate + 1.15
        ax.text(x, label_y, f"{rate:.1f}%", ha="center", fontsize=8.4, color=INK, weight="semibold")
    ax.set_xticks(xs, ["Ideal transfer", "25% gain loss", "25% leakage from wall charge"])
    ax.set_ylabel("Minimum coverage (%)", fontsize=8)
    ax.set_xlim(-0.32, 2.34)
    ax.set_ylim(79, 101)
    ax.set_yticks([80, 85, 90, 95, 100])
    ax.text(0.99, 95.42, "95% target", transform=ax.get_yaxis_transform(), ha="right", fontsize=7.0, color=MUTED)
    fig.text(0.08, 0.048, "During validation, every chip receives the reference test. C shows minimum cellwise coverage in an earlier",
             color=MUTED, fontsize=7.3)
    fig.text(0.08, 0.022, "synthetic wall-charge inference experiment with a 153.5 s budget and 5 fA terminal noise.",
             color=MUTED, fontsize=7.3)
    fig.text(0.08, 0.951, "From nanopore transport to a chip qualification test", fontsize=15, fontweight="bold", color=INK)
    save_figure(fig, target, "figure1")


def errorbars(ax, results, names, metric, target_scale):
    for i, (scenario, name) in enumerate(SCENARIOS.items()):
        rows = [results[scenario]["policies"][key][metric] for key in names]
        means = np.array([r["estimate"] for r in rows]) * target_scale
        low = means - np.array([r["low"] for r in rows]) * target_scale
        high = np.array([r["high"] for r in rows]) * target_scale - means
        x = np.arange(len(names)) + 0.20 * (2 * i - 1)
        ax.errorbar(x, means, yerr=np.maximum(0, [low, high]), fmt="o", ms=4.1, lw=1.15, capsize=2,
                    color=[BLUE, AMBER][i], label=name, zorder=4)
    ax.set_xticks(np.arange(len(names)), ["Rules", "PSD", "Raw", "Physics", "Phys. +\ncheck"])


def figure_two(target, results, rows):
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 4.7))
    fig.subplots_adjust(left=0.075, right=0.965, bottom=0.154, top=0.79, wspace=0.28, hspace=0.57)
    fig.text(0.075, 0.954, "Short-test decisions on simulated unseen lots", color=INK, fontsize=15, fontweight="bold")
    fig.text(0.075, 0.907, "Separate simulated reference measurement  ·  20 × 48 chips per scenario", color=MUTED, fontsize=8.3)
    ax = axes[0, 0]
    panel(ax, "A", "False accepts by screen")
    errorbars(ax, results, POLICIES, "false_accept", 100)
    ax.axhline(100 * RISK_TARGET[0], color=MUTED, lw=0.9, ls="--", zorder=2)
    ax.set_ylabel("False accepts (%)", fontsize=8)
    ax.set_ylim(bottom=0)
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=7.7, loc="upper left", bbox_to_anchor=(0.067, 0.902), ncol=2)

    ax = axes[0, 1]
    panel(ax, "B", "Test time including confirmation")
    errorbars(ax, results, POLICIES, "mean_minutes", 1)
    ax.axhline(FULL_MINUTES, color=MUTED, lw=0.9, ls="--", zorder=2)
    ax.set_ylabel("Minutes per chip", fontsize=8)
    ax.set_ylim(0, 67)
    ax.text(1.90, 61.5, "Full test for every chip", color=MUTED, fontsize=7.2)

    ax = axes[1, 0]
    panel(ax, "C", "Decision mix under adverse shift")
    cuts = [results["shifted"]["policies"][key] for key in POLICIES]
    pass_fraction = np.array([d["direct_pass_fraction"]["estimate"] for d in cuts])
    confirm_fraction = np.array([d["confirm_fraction"]["estimate"] for d in cuts])
    reject_fraction = 1 - pass_fraction - confirm_fraction
    x = np.arange(len(cuts))
    ax.bar(x, 100 * pass_fraction, color=TEAL, width=0.63, label="Pass", zorder=3)
    ax.bar(x, 100 * confirm_fraction, bottom=100 * pass_fraction, color="#e8b56a", width=0.63, label="Confirm", zorder=3)
    ax.bar(x, 100 * reject_fraction, bottom=100 * (pass_fraction + confirm_fraction), color=RED, width=0.63, label="Reject", zorder=3)
    ax.set_xticks(x, ["Rules", "PSD", "Raw", "Physics", "Phys. +\ncheck"])
    ax.set_ylabel("All chips (%)", fontsize=8)
    ax.set_ylim(0, 106)
    ax.legend(frameon=False, fontsize=7.1, loc="upper center", bbox_to_anchor=(0.5, -0.26), ncol=3)

    ax = axes[1, 1]
    panel(ax, "D", "Variation across shifted lots")
    paired = {}
    for row in rows:
        if row["scenario"] == "shifted" and row["policy"] in {"physics", "guarded"}:
            paired.setdefault(row["lot"], {})[row["policy"]] = 100 * row["false_accept"]
    ordered = sorted(paired.values(), key=lambda row: (row["physics"], row["guarded"]))
    x = np.arange(len(ordered)) + 1
    ax.plot(x, [r["physics"] for r in ordered], "o-", ms=2.8, lw=1, color=BLUE, label="Physics")
    ax.plot(x, [r["guarded"] for r in ordered], "s-", ms=2.5, lw=1, color=TEAL, label="Physics + check")
    ax.set_xlabel("Lots ranked by unguarded error", fontsize=8)
    ax.set_ylabel("False accepts (%)", fontsize=8)
    ax.axhline(5, color=MUTED, lw=0.8, ls="--")
    ax.set_xticks([1, 5, 10, 15, 20])
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, fontsize=7, loc="upper left")
    fig.text(0.075, 0.031, "False accepts are measured among reference failures. Intervals in A and B resample whole lots. Times are assumed.",
             fontsize=7.25, color=MUTED)
    save_figure(fig, target, "figure2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    anchor = json.loads((HERE / "transport_anchor.json").read_text(encoding="utf-8"))
    streams = [np.random.default_rng(seed) for seed in np.random.SeedSequence(SEED).spawn(5)]
    train, cal = simulate(streams[0], "D", 24), simulate(streams[1], "C", 14)
    cohorts = {"nominal": simulate(streams[2], "N", 20), "shifted": simulate(streams[3], "S", 20, shifted=True)}
    stats, thresholds, thresholds_match, guard, lots, devices = evaluate(train, cal, cohorts, streams[4])
    result = {
        "scope": "Synthetic decision stress test and separate prior synthetic transport evidence. No laboratory results.",
        "seed": SEED,
        "environment": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
                        "scikit_learn": sklearn.__version__, "matplotlib": matplotlib.__version__},
        "design": {"training_lots": 24, "calibration_lots": 14, "chips_per_lot": N_PER_LOT,
                   "bootstrap_resamples": N_BOOTSTRAP, "assumed_full_test_minutes": FULL_MINUTES,
                   "target_calibration_false_accept": RISK_TARGET[0], "target_calibration_false_reject": RISK_TARGET[1],
                   "reference_failure": "At least 9.5% normalized conductance drift or at least two interruptions on simulated full-duration test.",
                   "reference_endpoint_scope": "Planning assumptions for the simulator. Set experimental thresholds from instrument precision and the application specification before prospective testing.",
                   "interval_method": "95% percentile intervals from resampling whole test lots within scenario. Pairwise comparisons use the same lots and resamples. The intervals are conditional on the fitted policy and the simulated lot bank.",
                   "cost_model": "Short-test minutes + (60 minutes × fraction sent to confirmation). Full test comparand is 60 minutes under the same assumed accounting.",
                   "guard": "Defer if maximum absolute robust standardized fixture feature exceeds the training 99th percentile.",
                   "guard_threshold": guard,
                   "guarded_and_unguarded_score_thresholds_equal": thresholds_match,
                   "simulator_limit": "Short and reference endpoints share imposed latent wetting and aging states. PSD values are simulated aggregate features, not fitted time-series spectra. The chosen fixture markers and distributions are examples, without experimental calibration.",
                   "adverse_shift": "Unseen, sign-varying lot-level fixture drift with partially coupled chip drift and a modest wetting distribution shift. This is one constructed stress, not a general safety guarantee.",
                   "metrics": {"false_accept": "Immediate pass among all reference-failing chips.",
                               "false_reject": "Immediate reject among all reference-passing chips.",
                               "confirm_fraction": "Fraction of all chips sent to a longer test.",
                               "direct_pass_fraction": "Immediate pass among all chips.",
                               "mean_minutes": "Modeled mean device test minutes including confirmations."}},
        "policies": {k: {"label": v[0], "assumed_short_minutes": v[1], **thresholds[k]} for k, v in POLICIES.items()},
        "scenarios": stats,
        "transport_anchor": anchor,
    }
    (output / "results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    combined = []
    for scenario, info in stats.items():
        for policy, record in info["policies"].items():
            combined.append({"scenario": scenario, "policy": policy, "n": record["n"],
                             "reference_fail_n": record["reference_fail_n"], "false_accept_n": record["false_accept_n"],
                             "false_reject_n": record["false_reject_n"],
                             **{f"{m}_{label}": record[m][label] for m in METRICS for label in ["estimate", "low", "high"]}})
            print(f"{scenario:8} {policy:8} FA {record['false_accept']['estimate']:6.2%}  "
                  f"FR {record['false_reject']['estimate']:6.2%}  confirm {record['confirm_fraction']['estimate']:6.2%}  "
                  f"time {record['mean_minutes']['estimate']:5.2f} min")
    write_csv(output / "metrics.csv", combined)
    write_csv(output / "lot_metrics.csv", lots)
    write_csv(output / "device_predictions.csv", devices)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.1, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": GRID, "axes.labelcolor": INK,
                         "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.55,
                         "xtick.color": MUTED, "ytick.color": MUTED, "xtick.major.size": 0, "ytick.major.size": 0,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "svg.hashsalt": "nstc116-nanopore"})
    figure_one(output, anchor)
    figure_two(output, stats, lots)


if __name__ == "__main__":
    main()
