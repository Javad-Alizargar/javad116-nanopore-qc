"""Build the static StatWhy results page from the released research artifacts."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path


HERE = Path(__file__).resolve().parent
PUBLIC_FILES = (
    "figure1.png",
    "figure2.png",
    "results.json",
    "metrics.csv",
    "lot_metrics.csv",
    "enrollment_sensitivity.json",
)


def summary_html(results):
    scenario_labels = {"nominal": "Nominal simulation", "shifted": "Adverse fixture shift"}
    cards = []
    for key, label in scenario_labels.items():
        policies = results["scenarios"][key]["policies"]
        unguarded, guarded = policies["physics"], policies["guarded"]
        risk_before = unguarded["false_accept"]["estimate"]
        risk = guarded["false_accept"]
        referral = guarded["confirm_fraction"]["estimate"]
        minutes = guarded["mean_minutes"]["estimate"]
        cards.append(
            f"<div><strong>{label}</strong>"
            f"<p>False accepts were {risk['estimate']:.1%} with the fixture check "
            f"(95% lot-bootstrap interval {risk['low']:.1%}–{risk['high']:.1%}) "
            f"and {risk_before:.1%} without it. "
            f"The guarded policy sent {referral:.1%} of chips for confirmation and averaged "
            f"{minutes:.1f} modeled test minutes per chip.</p></div>"
        )
    comparison = results["scenarios"]["shifted"]["paired_guarded_minus_comparator"]["psd"]
    risk = comparison["false_accept"]
    minutes = comparison["mean_minutes"]["estimate"]
    note = (
        f"<p class=\"comparison-note\">In the adverse scenario, the guarded policy’s false-accept "
        f"difference versus the PSD feature analogue was {100 * risk['estimate']:+.1f} percentage points "
        f"(95% paired lot-bootstrap interval {100 * risk['low']:+.1f} to {100 * risk['high']:+.1f}). "
        f"Its modeled difference in time was {minutes:+.1f} minutes per chip.</p>"
    )
    return '<div class="summary" aria-label="Simulated operating points">' + "\n".join(cards) + "</div>" + note


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "dist")
    output = parser.parse_args().output.resolve()
    pilot = HERE / "pilot"
    results = json.loads((pilot / "results.json").read_text(encoding="utf-8"))
    source = (HERE / "website" / "index.html").read_text(encoding="utf-8")
    placeholder = "<!-- RELEASE_SUMMARY -->"
    if source.count(placeholder) != 1:
        raise ValueError("Website template must contain exactly one results placeholder")

    assets = output / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(source.replace(placeholder, summary_html(results)), encoding="utf-8")
    shutil.copyfile(HERE / "website" / "styles.css", output / "styles.css")
    checksums = []
    for name in PUBLIC_FILES:
        content = (pilot / name).read_bytes()
        (assets / name).write_bytes(content)
        checksums.append(f"{hashlib.sha256(content).hexdigest()}  {name}")
    (assets / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
