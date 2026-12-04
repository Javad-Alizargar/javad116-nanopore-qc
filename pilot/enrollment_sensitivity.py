"""Illustrative FY116 validation-enrollment sensitivity, using only simulated assumptions."""

import json
import math
from pathlib import Path


ALPHA = 0.05


def log_beta(a, b):
    return math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)


def beta_parameters(probability, intralot_correlation):
    concentration = (1 - intralot_correlation) / intralot_correlation
    return probability * concentration, (1 - probability) * concentration


def failure_distribution(devices, probability, intralot_correlation):
    if intralot_correlation == 0:
        return [math.comb(devices, k) * probability**k * (1 - probability)**(devices - k) for k in range(devices + 1)]
    a, b = beta_parameters(probability, intralot_correlation)
    return [math.comb(devices, k) * math.exp(log_beta(a + k, b + devices - k) - log_beta(a, b)) for k in range(devices + 1)]


def pooled_failure_distribution(lots, devices_per_lot, probability, intralot_correlation):
    within_lot = failure_distribution(devices_per_lot, probability, intralot_correlation)
    pooled = [1.0]
    for _ in range(lots):
        updated = [0.0] * (len(pooled) + devices_per_lot)
        for existing_count, existing_probability in enumerate(pooled):
            for new_count, new_probability in enumerate(within_lot):
                updated[existing_count + new_count] += existing_probability * new_probability
        pooled = updated
    return pooled


def probability_of_zero_misses(failures_by_lot, miss_rate, intralot_correlation):
    if intralot_correlation == 0:
        return (1 - miss_rate)**sum(failures_by_lot)
    a, b = beta_parameters(miss_rate, intralot_correlation)
    return math.exp(sum(log_beta(a, b + failures) - log_beta(a, b) for failures in failures_by_lot))


def one_sided_upper_if_zero(failures_by_lot, intralot_correlation):
    low, high = 0.0, 1.0
    for _ in range(55):
        candidate = (low + high) / 2
        if probability_of_zero_misses(failures_by_lot, candidate, intralot_correlation) > ALPHA:
            low = candidate
        else:
            high = candidate
    return high


def main():
    independent_minimum = {str(target): math.ceil(math.log(ALPHA) / math.log1p(-target)) for target in (0.10, 0.05)}
    enrollment = []
    for lots, devices in [(5, 30), (8, 30)]:
        for prevalence in (0.10, 0.20, 0.30):
            for failure_icc in (0.0, 0.05, 0.10):
                pooled = pooled_failure_distribution(lots, devices, prevalence, failure_icc)
                assert math.isclose(sum(pooled), 1.0, abs_tol=1e-10)
                enrollment.append({
                    "lots": lots,
                    "devices_per_lot": devices,
                    "reference_failure_prevalence": prevalence,
                    "reference_failure_icc": failure_icc,
                    "probability_of_at_least_29_reference_failures": round(sum(pooled[29:]), 6),
                    "probability_of_at_least_59_reference_failures": round(sum(pooled[59:]), 6),
                })

    zero_miss_sensitivity = []
    for failures in ([6] * 5, [1, 3, 6, 8, 12], [6] * 8):
        for miss_icc in (0.0, 0.05, 0.10):
            upper = one_sided_upper_if_zero(failures, miss_icc)
            if miss_icc == 0:
                assert math.isclose(upper, 1 - ALPHA**(1 / sum(failures)), abs_tol=1e-10)
            zero_miss_sensitivity.append({
                "reference_failures_per_lot": failures,
                "conditional_miss_icc": miss_icc,
                "one_sided_95_upper_if_zero_misses": round(upper, 6),
            })

    audit = {
        "purpose": "Prospective planning sensitivity only. No pilot observations, supplier data, or qualification results are used.",
        "model": "Independent lots and exchangeable devices within each lot. Beta-binomial counts at specified mean and ICC. Failure prevalence ICC and conditional miss ICC refer to different outcomes. The clustered zero-miss bound conditions on observed per-lot failure counts and assumes an ICC; it is not a guarantee for new lots.",
        "one_sided_alpha": ALPHA,
        "minimum_independent_failing_devices_if_zero_misses": independent_minimum,
        "enrollment_scenarios": enrollment,
        "zero_miss_sensitivity": zero_miss_sensitivity,
    }
    output = Path(__file__).with_name("enrollment_sensitivity.json")
    output.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    for scenario in enrollment:
        if scenario["reference_failure_icc"] == 0.05:
            print(scenario)
    print(zero_miss_sensitivity)


if __name__ == "__main__":
    main()
