import json
import unittest
from pathlib import Path

from solver import DEFAULTS, METHODS, Experiment, InputError


class SolverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.experiment = Experiment()
        root = Path(__file__).resolve().parent.parent
        reference = root / "pilot" / "results.json"
        if not reference.exists():
            reference = root / "preliminary" / "results.json"
        cls.reference = json.loads(reference.read_text(encoding="utf-8"))

    def test_reproduces_original_operating_points_and_bootstrap(self):
        for method in METHODS:
            with self.subTest(method=method):
                result = self.experiment.solve({**DEFAULTS, "method": method})
                original = self.reference["policies"][method]
                self.assertAlmostEqual(original["pass_below"], result["thresholds"]["pass_below"])
                self.assertAlmostEqual(original["reject_above"], result["thresholds"]["reject_above"])
                self.assertAlmostEqual(original["calibration_false_accept"], result["calibration"]["false_accept_rate"])
                self.assertAlmostEqual(original["calibration_false_reject"], result["calibration"]["false_reject_rate"])
                for scenario, now in result["holdout"].items():
                    frozen = self.reference["scenarios"][scenario]["policies"][method]
                    self.assertEqual(now["false_accepts"], frozen["false_accept_n"])
                    self.assertEqual(now["false_rejects"], frozen["false_reject_n"])
                    self.assertEqual(now["confirm"], frozen["confirm_n"])
                    for current, previous in (("false_accept_rate", "false_accept"), ("false_reject_rate", "false_reject"),
                                              ("confirm_rate", "confirm_fraction"), ("minutes_per_chip", "mean_minutes")):
                        self.assertAlmostEqual(now[current], frozen[previous]["estimate"])
                        self.assertAlmostEqual(now["intervals_95"][current][0], frozen[previous]["low"])
                        self.assertAlmostEqual(now["intervals_95"][current][1], frozen[previous]["high"])

    def test_stricter_limits_change_the_heldout_result(self):
        strict = self.experiment.solve({"max_false_accept_pct": 2, "max_false_reject_pct": 3})
        baseline = self.experiment.solve({})
        self.assertNotEqual(baseline["thresholds"], strict["thresholds"])
        self.assertEqual(strict["calibration"]["false_accepts"], 3)
        self.assertEqual(strict["calibration"]["false_rejects"], 15)
        self.assertEqual(strict["holdout"]["nominal"]["false_accepts"], 2)
        self.assertEqual(strict["holdout"]["shifted"]["false_accepts"], 1)
        self.assertEqual(strict["holdout"]["nominal"]["minutes_per_chip"], 53.8125)
        self.assertEqual(strict["holdout"]["shifted"]["minutes_per_chip"], 58)

    def test_zero_calibration_errors_allows_deferral(self):
        zero = self.experiment.solve({"max_false_accept_pct": 0, "max_false_reject_pct": 0})
        self.assertEqual(zero["calibration"]["false_accepts"], 0)
        self.assertEqual(zero["calibration"]["false_rejects"], 0)
        self.assertEqual(zero["holdout"]["nominal"]["minutes_per_chip"], 63.4375)
        self.assertEqual(zero["holdout"]["shifted"]["minutes_per_chip"], 64)

    def test_auto_model_selection_ignores_holdout_labels(self):
        original = Experiment()
        perturbed = Experiment()
        for name in ("nominal", "shifted"):
            group = perturbed.data["groups"][name]
            group["reference_fail"] = [not value for value in group["reference_fail"]]
        options = {"method": "auto", "reference_minutes": 45}
        expected = original.solve(options)
        actual = perturbed.solve(options)
        for key in ("thresholds", "method", "method_search", "calibration"):
            self.assertEqual(expected[key], actual[key])
        self.assertNotEqual(expected["holdout"], actual["holdout"])

    def test_validation_rejects_out_of_range_malformed_and_unknown_values(self):
        invalid = (None, [], {"method": "unknown"}, {"max_false_accept_pct": -1},
                   {"max_false_reject_pct": 31}, {"reference_minutes": True},
                   {"reference_minutes": float("nan")}, {"reference_minutes": []}, {"unknown": 30})
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(InputError):
                self.experiment.solve(value)


if __name__ == "__main__":
    unittest.main()
