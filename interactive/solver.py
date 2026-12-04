"""Calibrate two decision thresholds, then evaluate the held-out synthetic lots."""

import gzip
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path


METHODS = ("rules", "psd", "raw", "physics", "guarded")
DEFAULTS = {"method": "guarded", "max_false_accept_pct": 5, "max_false_reject_pct": 8,
            "reference_minutes": 60}
FIXTURE = Path(__file__).with_name("solver_fixture.json.gz")


class InputError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def validate(raw):
    if not isinstance(raw, dict):
        raise InputError("request", "請以 JSON 物件提交條件。")
    if raw.keys() - DEFAULTS.keys():
        raise InputError("request", "輸入包含求解器不支援的參數。")
    params = DEFAULTS | raw
    if params["method"] not in (*METHODS, "auto"):
        raise InputError("method", "請選擇清單內的篩檢方法。")
    ranges = {"max_false_accept_pct": (0, 30), "max_false_reject_pct": (0, 30),
              "reference_minutes": (5, 240)}
    for key, (lo, hi) in ranges.items():
        val = params[key]
        if type(val) not in (int, float) or not lo <= val <= hi:
            raise InputError(key, f"請輸入介於 {lo} 與 {hi} 的數值。")
        params[key] = float(val)
    return params


def inputs(group, method):
    signals = group["scores"]["physics" if method == "guarded" else method]
    eligibility = group["guard_allowed"] if method == "guarded" else [True] * len(signals)
    return signals, eligibility


def rule(score, eligible, pass_below, reject_above):
    if eligible and score < pass_below:
        return "pass"
    if eligible and score > reject_above:
        return "reject"
    return "confirm"


def point_rates(rows, limits, short, full):
    """Pull numerators and metrics from counts, keeping zero denominators explicit."""
    n, fail, passed, rejected, actual_fa, actual_fr = rows
    confirm = n - passed - rejected
    return {
        "chips": n,
        "reference_failures": fail,
        "reference_passes": n - fail,
        "false_accepts": actual_fa,
        "false_rejects": actual_fr,
        "immediate_pass": passed,
        "immediate_reject": rejected,
        "confirm": confirm,
        "false_accept_rate": actual_fa / fail if fail else None,
        "false_reject_rate": actual_fr / (n - fail) if n > fail else None,
        "confirm_rate": confirm / n,
        "minutes_per_chip": short + full * confirm / n,
        "scope": limits,
    }


def count_lots(group, method, bounds):
    values, eligible = inputs(group, method)
    counts = [[0, 0, 0, 0, 0, 0] for _ in group["lot_names"]]
    for stage, signal, allowed, failed in zip(group["lot_index"], values, eligible, group["reference_fail"]):
        selected = counts[stage]
        outcome = rule(signal, allowed, *bounds)
        selected[0] += 1
        selected[1] += int(failed)
        selected[2] += int(outcome == "pass")
        selected[3] += int(outcome == "reject")
        selected[4] += int(outcome == "pass" and failed)
        selected[5] += int(outcome == "reject" and not failed)
    return counts


def quantile(samples, p):
    clean = sorted(v for v in samples if v is not None)
    if not clean:
        return None
    location = (len(clean) - 1) * p
    left = math.floor(location)
    return clean[left] + (clean[math.ceil(location)] - clean[left]) * (location - left)


class Experiment:
    def __init__(self, path=FIXTURE):
        content = path.read_bytes()
        self.fixture_sha = hashlib.sha256(content).hexdigest()
        self.data = json.loads(gzip.decompress(content))
        self.calibration = self.data["groups"]["calibration"]

    @lru_cache(maxsize=256)
    def calibrate(self, method, max_fa, max_fr):
        # Candidate pairs follow the ordering and strict comparisons in the original run.
        values, eligibility = inputs(self.calibration, method)
        failures = self.calibration["reference_fail"]
        fail_n = sum(failures)
        pass_n = len(failures) - fail_n
        eligible_values = sorted((x, failed) for x, allowed, failed in zip(values, eligibility, failures) if allowed)
        allowed_failed = sum(1 for _, failed in eligible_values if failed)
        bounds = [-math.inf, *sorted(set(values)), math.inf]

        less = equal_end = less_failed = eligible_fail_through = 0
        feasible_left, feasible_right = [], []
        for bound in bounds:
            while less < len(eligible_values) and eligible_values[less][0] < bound:
                less_failed += eligible_values[less][1]
                less += 1
            while equal_end < len(eligible_values) and eligible_values[equal_end][0] <= bound:
                eligible_fail_through += eligible_values[equal_end][1]
                equal_end += 1
            greater = len(eligible_values) - equal_end
            greater_passed = greater - (allowed_failed - eligible_fail_through)
            feasible_left.append(less if less_failed * 100 <= max_fa * fail_n else -1)
            feasible_right.append(greater if greater_passed * 100 <= max_fr * pass_n else -1)

        # Suffix argmax chooses the earliest right threshold on ties.
        last = len(bounds) - 1
        suffix_best = [last] * len(bounds)
        for pos in range(last - 1, -1, -1):
            next_best = suffix_best[pos + 1]
            suffix_best[pos] = pos if feasible_right[pos] >= feasible_right[next_best] else next_best
        best = (-1, 0, last)
        for pos, release_count in enumerate(feasible_left):
            right = suffix_best[pos]
            direct_total = release_count + feasible_right[right]
            if release_count >= 0 and feasible_right[right] >= 0 and direct_total > best[0]:
                best = direct_total, pos, right
        return bounds[best[1]], bounds[best[2]]

    def assess(self, group_id, method, limits, short, full):
        group = self.data["groups"][group_id]
        counts = count_lots(group, method, limits)
        total = tuple(map(sum, zip(*counts)))
        summary = point_rates(total, group_id, short, full)
        if group_id != "calibration":
            columns = list(zip(*counts))
            lot_samples = group["bootstrap"]
            n, fail, passed, rejected, fa, fr = [
                [sum(x * y for x, y in zip(vals, sample)) for sample in lot_samples]
                for vals in columns
            ]
            summary["intervals_95"] = {
                field: [quantile(series, .025), quantile(series, .975)]
                for field, series in {
                    "false_accept_rate": [a / f if f else None for a, f in zip(fa, fail)],
                    "false_reject_rate": [b / (v - f) if v > f else None for b, v, f in zip(fr, n, fail)],
                    "confirm_rate": [(v - p - r) / v for v, p, r in zip(n, passed, rejected)],
                    "minutes_per_chip": [short + full * (v - p - r) / v for v, p, r in zip(n, passed, rejected)],
                }.items()
            }
            summary["lots"] = [{"lot": lot, **point_rates(row, group_id, short, full)}
                               for lot, row in zip(group["lot_names"], counts)]
            risk_sets = [row for row in summary["lots"] if row["false_accept_rate"] is not None]
            summary["worst_lot"] = max(risk_sets, key=lambda row: (row["false_accept_rate"], row["lot"])) if risk_sets else None
        return summary

    def solve(self, request):
        params = validate(request)
        full_minutes = params["reference_minutes"]
        methods = METHODS if params["method"] == "auto" else (params["method"],)
        candidates = []
        for name in methods:
            limits = self.calibrate(name, params["max_false_accept_pct"], params["max_false_reject_pct"])
            short = self.data["short_minutes"][name]
            calibration = self.assess("calibration", name, limits, short, full_minutes)
            candidates.append((calibration["minutes_per_chip"], name, limits, short, calibration))
        _, method, limits, short, cal = min(candidates, key=lambda row: row[0])
        return {
            "schema": 1,
            "fixture": {"name": self.data["version"], "sha256": self.fixture_sha,
                        "training_lots": self.data["training_lots"], "calibration_lots": len(self.calibration["lot_names"]),
                        "bootstrap_replicates": self.data["bootstraps"]},
            "inputs": params,
            "method": method,
            "thresholds": {"pass_below": limits[0] if math.isfinite(limits[0]) else None,
                           "reject_above": limits[1] if math.isfinite(limits[1]) else None},
            "short_minutes": short,
            "calibration": cal,
            "method_search": [{"method": item[1], "calibrated_minutes_per_chip": item[0],
                               "calibrated_confirm_rate": item[4]["confirm_rate"]} for item in candidates],
            "holdout": {group: self.assess(group, method, limits, short, full_minutes)
                        for group in ("nominal", "shifted")},
        }
