# 奈米孔晶片電性篩檢

本專案附於 Javad Alizargar（國立臺北護理健康大學）的國科會 116 年度研究計畫。[StatWhy 互動求解器](https://statwhy.com/javad116)接受篩檢誤差上限與耗時設定，先在校準批次搜尋門檻，再回傳兩個保留批次情境的估計、分母與批次重抽樣區間。

[API 說明及本機執行方式](interactive/README.md)提供可直接呼叫的 POST 接口、輸入範例、合成資料來源及重現步驟。[最新版圖 1](figures-zh-TW/figure1-cm03/)與[原始繁體中文研究圖](figures-zh-TW/)含向量版與製圖資料。研究圖報告固定基準條件；求解器會依輸入重新計算。

Electrical qualification of silicon nitride nanopore chips, with a public deterministic threshold solver and an archived synthetic evaluation. The code and data accompany a proposed experimental study at the National Taipei University of Nursing and Health Sciences.

The main evaluation is a synthetic stress test. It asks whether a short pre-use electrical screen can make useful decisions on a new lot, while sending uncertain chips to a longer reference test. The simulator separates training, threshold calibration, and evaluation by lot. The figures and tables report false accepts, false rejects, confirmation burden, and time under the stated cost assumptions. A separate numerical transport example illustrates measurement ambiguity. These materials contain no laboratory chip measurements.

## Reproduce the analysis

Install the packages listed in `requirements.txt`, then run the simulation and prospective enrollment calculations. Python 3.10 was used for the reference run. Published numbers, assumptions, and exact package versions are recorded in `pilot/results.json`.

```text
python -m pip install -r requirements.txt
python pilot/run_preliminary.py --output reproduced
python pilot/enrollment_sensitivity.py
```

`pilot/transport_anchor.json` records the earlier numerical results used in Figure 1 and identifies their source. `pilot/metrics.csv` reports scenario-by-policy summaries, `pilot/lot_metrics.csv` gives lot-level results, and `pilot/device_predictions.csv` provides the synthetic device-level decision records. The interval estimates resample whole evaluation lots and are conditional on the simulated setting and fitted policies. The independent enrollment sensitivity model varies prevalence and intra-lot correlation for prospective planning.

## Build the archived preliminary results page

```text
python build_static.py
python -m http.server 8000 --directory dist
```

This static build preserves the earlier format and checksums. For the current interactive interface and solver, use `python -B interactive/server.py --preview`. See [the corrected transport software](https://doi.org/10.5281/zenodo.23393007) for the companion nanopore transport model.
