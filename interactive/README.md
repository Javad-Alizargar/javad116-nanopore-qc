# 奈米孔晶片電性篩檢求解器

[StatWhy 互動工具](https://statwhy.com/javad116)以原始合成實驗的模型分數搜尋成對電性篩檢門檻，並在不參與校準的批次計算誤放行、誤拒絕、複驗比例及耗時。`solver.py` 僅使用 Python 標準函式庫。公開工具與 API 皆不需要金鑰。

## 在本機試用

從本目錄執行下列指令，再開啟 `http://127.0.0.1:7316/javad116/`。此模式提供介面及 API。網站上連結的研究圖表與資料屬正式站點附件。

```sh
python -B server.py --preview
python -B test_solver.py -v
```

## 求解 API

`POST /javad116/api/solve` 接受 `application/json`。

```json
{
  "method": "guarded",
  "max_false_accept_pct": 5,
  "max_false_reject_pct": 8,
  "reference_minutes": 60
}
```

`method` 可為 `rules`、`psd`、`raw`、`physics`、`guarded` 或 `auto`。兩個風險上限以百分數輸入，範圍均為 0–30。完整測試時間範圍為 5–240 分鐘。省略欄位時採用範例中的預設值。無效參數傳回 HTTP 422 及錯誤欄位。零風險上限仍允許送複驗。

回應提供 `method`、`thresholds`、`calibration`、`holdout.nominal`、`holdout.shifted`、原始參數與資料版本。`thresholds.pass_below` 與 `thresholds.reject_above` 使用嚴格小於及大於，`null` 表示對應的直接判定不使用。比率及信賴區間以 0–1 的比例回傳。最壞批次依觀察到的誤放行率排序，須一併閱讀失敗分母。

```sh
curl https://statwhy.com/javad116/api/solve \
  -H 'Content-Type: application/json' \
  -d '{"method":"guarded","max_false_accept_pct":2,"max_false_reject_pct":3,"reference_minutes":60}'
```

## 資料來源與再生

`solver_fixture.json.gz` 由固定種子 1162027 的原始分析再生，包含校準和保留批次的已配適分數、合成參考標記與原始批次 bootstrap 重抽樣權重。完整環境版本見 `../pilot/results.json`。再生需要原始分析的 Python 依賴。壓縮檔即為線上後端載入的資料，回應會提供其 SHA-256。

```sh
python -m pip install -r ../requirements.txt
python -B export_fixture.py --simulation ../pilot/run_preliminary.py
python -B test_solver.py -v
```

## 解讀範圍

求解在校準批次觀察到的雙誤差上限內，使直接判定數最多。若選擇 `auto`，則比較各方法的校準耗時。兩項決策均不使用保留批次結果。重複探索使用相同保留批次，信賴區間以整批重抽樣並以所選合成情境與已配適模型為條件。這些結果支持研究設計決策，實際晶片效能尚待後續量測。

`deployment/` 保存獨立 loopback 服務及僅影響求解路徑的 Nginx 設定範例。靜態介面由 StatWhy 現有網站提供。後端在 `127.0.0.1:7316` 執行。
