"""Freeze the scores and bootstrap draws needed by the live threshold solver."""

import argparse
import gzip
import importlib.util
import json
from pathlib import Path

import numpy as np


APP = Path(__file__).resolve().parent


def load_simulation(path):
    spec = importlib.util.spec_from_file_location("original_screening_experiment", path)
    program = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(program)
    return program


def compress_bootstrap(random, trials, lot_count):
    draws = random.integers(0, lot_count, (trials, lot_count))
    return [np.bincount(draw, minlength=lot_count).tolist() for draw in draws]


def export(path, output):
    pilot = load_simulation(path)
    generators = [np.random.default_rng(seed) for seed in np.random.SeedSequence(pilot.SEED).spawn(5)]
    train = pilot.simulate(generators[0], "D", 24)
    groups = {
        "calibration": pilot.simulate(generators[1], "C", 14),
        "nominal": pilot.simulate(generators[2], "N", 20),
        "shifted": pilot.simulate(generators[3], "S", 20, shifted=True),
    }
    guard = float(np.quantile(pilot.fixture_distance(train, train), 0.99))
    experiment = {
        "version": "synthetic-chip-lot-1162027",
        "seed": pilot.SEED,
        "training_lots": 24,
        "bootstraps": pilot.N_BOOTSTRAP,
        "guard_threshold": guard,
        "short_minutes": {name: policy[1] for name, policy in pilot.POLICIES.items()},
        "groups": {},
    }
    for name, group in groups.items():
        lots, indices = np.unique(group["lot"], return_inverse=True)
        recorded = {
            "lot_names": lots.tolist(),
            "lot_index": indices.tolist(),
            "reference_fail": group["reference_fail"].tolist(),
            "guard_allowed": (pilot.fixture_distance(train, group) <= guard).tolist(),
            "scores": {method: pilot.risk_score(train, group, method).tolist()
                       for method in ("rules", "psd", "raw", "physics")},
        }
        if name != "calibration":
            recorded["bootstrap"] = compress_bootstrap(generators[4], pilot.N_BOOTSTRAP, len(lots))
        experiment["groups"][name] = recorded
    encoded = json.dumps(experiment, separators=(",", ":"), allow_nan=False).encode()
    with output.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=9, mtime=0) as data:
            data.write(encoded)
    print(f"{output}: {output.stat().st_size:,} bytes; calibration has {len(groups['calibration']['lot'])} chips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulation", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=APP / "solver_fixture.json.gz")
    args = parser.parse_args()
    export(args.simulation.resolve(), args.output)
