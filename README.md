# Electrical qualification of silicon nitride nanopore chips

This repository accompanies Javad Alizargar's FY116 NSTC proposal at the National Taipei University of Nursing and Health Sciences. The [preliminary evidence page](https://statwhy.com/javad116) presents two multipanel figures and downloadable results.

The main evaluation is a synthetic stress test. It asks whether a short pre-use electrical screen can make useful decisions on a new lot, while sending uncertain chips to a longer reference test. The simulator separates training, threshold calibration, and evaluation by lot. The figures and tables report false accepts, false rejects, confirmation burden, and time under the stated cost assumptions. A separate numerical transport example illustrates measurement ambiguity. These materials contain no laboratory chip measurements.

## Reproduce the analysis

Install the packages listed in `requirements.txt`, then run the simulation and prospective enrollment calculations. Python 3.10 was used for the reference run. Published numbers, assumptions, and exact package versions are recorded in `pilot/results.json`.

```text
python -m pip install -r requirements.txt
python pilot/run_preliminary.py --output reproduced
python pilot/enrollment_sensitivity.py
```

`pilot/transport_anchor.json` records the earlier numerical results used in Figure 1 and identifies their source. `pilot/metrics.csv` reports scenario-by-policy summaries, `pilot/lot_metrics.csv` gives lot-level results, and `pilot/device_predictions.csv` provides the synthetic device-level decision records. The interval estimates resample whole evaluation lots and are conditional on the simulated setting and fitted policies. The independent enrollment sensitivity model varies prevalence and intra-lot correlation for prospective planning.

## Build the results page

```text
python build_static.py
python -m http.server 8000 --directory dist
```

The static build reads the same published result files and includes their SHA-256 checksums. See [the corrected transport software](https://doi.org/10.5281/zenodo.23393007) for the companion nanopore solver.
