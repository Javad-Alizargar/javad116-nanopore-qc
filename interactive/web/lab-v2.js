const byId = (id) => document.getElementById(id);
const endpoint = "/javad116/api/solve";
const methods = {
  guarded: "物理特徵＋治具偏移檢查",
  physics: "物理特徵",
  raw: "原始電性特徵",
  psd: "雜訊功率頻譜特徵",
  rules: "固定電性判斷規則",
};
const scenarios = { nominal: "一般批次", shifted: "治具偏移" };
const percent = (value) => value == null ? "—" : `${(100 * value).toFixed(1)}%`;
const minutes = (value) => value == null ? "—" : value.toFixed(1);
const rateText = (numerator, denominator) => `${numerator}／${denominator}（${denominator ? percent(numerator / denominator) : "無分母"}）`;

const form = byId("policy-form");
let last = null;
let active = null;

function currentInputs() {
  return {
    method: byId("method").value,
    max_false_accept_pct: byId("max_false_accept_pct").valueAsNumber,
    max_false_reject_pct: byId("max_false_reject_pct").valueAsNumber,
    reference_minutes: byId("reference_minutes").valueAsNumber,
  };
}

function announce(text, error = false) {
  const element = byId("status");
  element.classList.toggle("error", error);
  element.textContent = text;
}

function interval([low, high], format) {
  return low == null || high == null ? "區間無法估計" : `${format(low)}–${format(high)}`;
}

function makeCell(value, ci) {
  const cell = document.createElement("td");
  if (!ci) {
    cell.textContent = value;
    return cell;
  }
  const estimate = document.createElement("span");
  estimate.className = "cell-estimate";
  estimate.textContent = value;
  const range = document.createElement("span");
  range.className = "cell-ci";
  range.textContent = ci;
  cell.append(estimate, range);
  return cell;
}

function displaySummaryRows(holdout) {
  const rows = byId("scenario-rows");
  rows.replaceChildren();
  for (const [name, values] of Object.entries(holdout)) {
    const row = document.createElement("tr");
    const ci = values.intervals_95;
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = scenarios[name];
    row.append(
      label,
      makeCell(rateText(values.false_accepts, values.reference_failures), interval(ci.false_accept_rate, percent)),
      makeCell(rateText(values.false_rejects, values.reference_passes), interval(ci.false_reject_rate, percent)),
      makeCell(rateText(values.confirm, values.chips), interval(ci.confirm_rate, percent)),
      makeCell(minutes(values.minutes_per_chip), interval(ci.minutes_per_chip, minutes)),
    );
    rows.append(row);
  }
}

function displayLotRows(holdout) {
  const rows = byId("lot-rows");
  rows.replaceChildren();
  for (const [name, values] of Object.entries(holdout)) {
    for (const lot of values.lots) {
      const row = document.createElement("tr");
      const lotLabel = document.createElement("th");
      lotLabel.scope = "row";
      lotLabel.textContent = lot.lot;
      row.append(makeCell(scenarios[name]), lotLabel,
        makeCell(rateText(lot.false_accepts, lot.reference_failures)),
        makeCell(rateText(lot.false_rejects, lot.reference_passes)),
        makeCell(rateText(lot.confirm, lot.chips)), makeCell(minutes(lot.minutes_per_chip)));
      rows.append(row);
    }
  }
}

function displayThresholds(result) {
  const { pass_below: pass, reject_above: reject } = result.thresholds;
  const digits = (value) => value.toFixed(5);
  byId("low-threshold").textContent = pass == null ? "無直接放行" : `分數 < ${digits(pass)}`;
  byId("high-threshold").textContent = reject == null ? "無直接拒絕" : `分數 > ${digits(reject)}`;
  byId("confirm-threshold").textContent = pass != null && reject != null ? `分數在 ${digits(pass)}–${digits(reject)}，含端點` : "其餘分數送複驗";
  byId("guard-note").hidden = result.method !== "guarded";
}

function displayResult(result) {
  byId("analysis").hidden = false;
  byId("download").hidden = false;
  byId("solved-method").textContent = methods[result.method];
  byId("split-meta").textContent = `配適 ${result.fixture.training_lots} 批｜校準 ${result.fixture.calibration_lots} 批｜保留 20 批／情境`;
  displayThresholds(result);
  const cal = result.calibration;
  const inputs = result.inputs;
  byId("calibration-counts").textContent = `校準觀察值：誤放行 ${rateText(cal.false_accepts, cal.reference_failures)}、誤拒絕 ${rateText(cal.false_rejects, cal.reference_passes)}、送複驗 ${rateText(cal.confirm, cal.chips)}。`;
  const searchDetails = byId("method-search");
  searchDetails.hidden = inputs.method !== "auto";
  searchDetails.open = false;
  const candidates = byId("candidate-list");
  candidates.replaceChildren();
  for (const item of result.method_search) {
    const li = document.createElement("li");
    li.textContent = `${methods[item.method]}：${minutes(item.calibrated_minutes_per_chip)} 分鐘／顆（送複驗 ${percent(item.calibrated_confirm_rate)}）`;
    candidates.append(li);
  }
  displaySummaryRows(result.holdout);
  displayLotRows(result.holdout);
  const compare = Object.entries(result.holdout).map(([name, value]) => {
    const difference = value.minutes_per_chip - inputs.reference_minutes;
    if (Math.abs(difference) < .05) return `${scenarios[name]}耗時相近`;
    return `${scenarios[name]}${difference > 0 ? "增加" : "節省"} ${minutes(Math.abs(difference))} 分鐘`;
  });
  byId("time-comparison").textContent = `直接完整測試為 ${minutes(inputs.reference_minutes)} 分鐘／顆。相較之下，${compare.join("，")}。`;
  const tails = Object.entries(result.holdout).flatMap(([name, values]) => {
    const lot = values.worst_lot;
    return lot ? [`${scenarios[name]} ${lot.lot} 批 ${rateText(lot.false_accepts, lot.reference_failures)}`] : [];
  });
  const math = `短測 ${minutes(result.short_minutes)} 分鐘＋送複驗比例 × ${minutes(inputs.reference_minutes)} 分鐘。`;
  byId("lot-note").textContent = `${math} 最高單批誤放行：${tails.join("；")}。`;
  announce(`已完成求解。校準限制為誤放行 ${inputs.max_false_accept_pct}%、誤拒絕 ${inputs.max_false_reject_pct}%。`);
}

async function solve() {
  if (!form.reportValidity()) return;
  if (active) active.abort();
  const controller = new AbortController();
  const requested = JSON.stringify(currentInputs());
  active = controller;
  const timeout = window.setTimeout(() => controller.abort("timeout"), 12000);
  byId("submit").disabled = true;
  byId("results").setAttribute("aria-busy", "true");
  announce("伺服器正在求解門檻並評估保留批次。");
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: requested,
      signal: controller.signal,
    });
    const type = response.headers.get("Content-Type") || "";
    if (!type.includes("application/json")) throw new Error("暫時無法連線至求解器。上次成功的結果仍可查看。");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "這次求解未完成，請稍後重試。");
    if (controller !== active) return;
    last = data;
    displayResult(data);
    if (JSON.stringify(currentInputs()) !== requested) announce("已完成先前條件的求解。表單條件已變更，請重新求解。");
  } catch (error) {
    if (controller !== active) return;
    const note = controller.signal.reason === "timeout" ? "等候後端回應逾時，請再次求解。"
      : error.message === "Failed to fetch" ? "連線中斷，請重試。" : error.message;
    announce(note, true);
  } finally {
    window.clearTimeout(timeout);
    if (controller === active) {
      active = null;
      byId("submit").disabled = false;
      byId("results").removeAttribute("aria-busy");
    }
  }
}

form.addEventListener("submit", (event) => { event.preventDefault(); void solve(); });
form.addEventListener("input", () => {
  if (last && !active) announce("條件已變更，請重新求解。下方仍顯示上次結果。");
});

for (const button of document.querySelectorAll(".presets button")) {
  button.addEventListener("click", () => {
    byId("max_false_accept_pct").value = button.dataset.fa;
    byId("max_false_reject_pct").value = button.dataset.fr;
    void solve();
  });
}

byId("download").addEventListener("click", () => {
  if (!last) return;
  const blob = new Blob([JSON.stringify(last, null, 2) + "\n"], { type: "application/json" });
  const local = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = local;
  link.download = "javad116-solver-result.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(local), 1000);
});

void solve();
