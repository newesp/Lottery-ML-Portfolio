# 自主實驗探索紀錄

此紀錄追蹤 `lottery-model-research` 執行的候選模型探索、假設驗證與淘汰結果。

## 驗證規則與防過擬合門檻

1. **雙階段時序切分**：每個候選方案都由 `lottery-ml experiments evaluate-candidate --record-trial` 評估，取近 1 年滾動視窗（`eval_years=1`，約 105 期）按時間中位切分為前半 `screening` 期（約 52 期，挑選該方案最佳子方法）與後半 `recent` 期（約 53 期，獨立時段複驗），合計即完整 1 年（`combined`）。
2. **多重檢定修正**：每次執行會追加至 `artifacts/research/trials.jsonl`，並依累積試驗總數自動套用 Bonferroni 區間修正，避免因大量試誤把隨機波動誤判為預測能力提升。
3. **執行成本上限**：單期未快取預測平均耗時不得超過 45 秒。
4. **晉升流程**：通過雙階段門檻的純設定候選，僅能先納入 `configs/experiments/forward-methods.json` 的 `parallel_protocols` 進行開獎前平行盲測，再交由 `lottery-model-review` 登記 104 期正式前瞻比較；研究軌不得直接改動正式出號版 `published`。

## 2026-12-05　第一輪探索（試驗 #1～#2）：強 L2 羅吉斯迴歸通過機率門檻，EWM-50 頻率未過關

基準缺口來自 [walk-forward-v2.json](../artifacts/experiments/walk-forward-v2.json)（截至 `2026-12-03` 共 105 期）：`rolling-v2/adjusted` 的 Brier score 在第一區為 `0.13451`、第二區為 `0.11213`，皆明顯遜於均勻基準 `0.13296`／`0.10938`，校準分箱顯示未剪枝隨機森林（`rf-leaf10`）輸出過度分散；命中數方面，`rolling-v2/historical_frequency`（第一區 `1.057` 顆、第二區 `0.152`）高於 `forward-v1/model`（`0.848`／`0.095`），但尚未測試近期加權頻率是否優於八年等權頻率。

本次驗證窗口均為 `as_of=2026-12-05`、`eval_start=2025-12-05`、`recent_start=2026-06-08`（`data_through=2026-12-03`），共 104 期（`screening` 52 期、`recent` 52 期，`skipped=0`）。

### 試驗 #1：`rolling-logreg-shrink`（通過，納入平行前瞻觀察）

- **假設與改動**：保留八年滾動視窗與 `lifetime_rate` 頻率來源，將未剪枝隨機森林替換為強 L2 正規化 `logistic_regression`（`C=0.01`，第一區用 `frequency_gap`、第二區用 `frequency`，[selection-logreg-shrink.json](../configs/experiments/selection-logreg-shrink.json)），並於 `capped-simplex` 投影後搭配均勻收縮權重（`area1=0.85`、`area2=0.90`，[rolling-logreg-shrink.json](../configs/experiments/rolling-logreg-shrink.json)），目標改善第一、二區 Brier score。
- **速度與多重檢定**：單期未快取平均耗時 `7.84` 秒（`<= 45s`）；累積試驗數 `1`，`bonferroni_alpha = 0.05`。
- **Brier 表現（兩區皆由 `rolling-logreg-shrink/raw` 勝出並通過門檻）**：
  - **第一區**：`screening` `0.13293`（比 `v1/raw` 降 `0.00182`、比 `v2/adjusted` 降 `0.00145`）、`recent` `0.13303`（比 `v1/raw` 降 `0.00149`、比 `v2/adjusted` 降 `0.00169`）、`combined` `0.13298`（距均勻基準 `+0.00002 <= 0.0005`）。Bonferroni 區間：對 `v1/raw` 為 `[+0.00085, +0.00240]`、對 `v2/adjusted` 為 `[+0.00075, +0.00237]`，下界皆大於 `0`。
  - **第二區**：`screening` `0.10906`（比 `v1/raw` 降 `0.00226`、比 `v2/adjusted` 降 `0.00236`）、`recent` `0.10951`（比 `v1/raw` 降 `0.00263`、比 `v2/adjusted` 降 `0.00322`）、`combined` `0.10928`（距均勻基準 `-0.00009 <= 0.0005`）。Bonferroni 區間：對 `v1/raw` 為 `[+0.00120, +0.00372]`、對 `v2/adjusted` 為 `[+0.00145, +0.00410]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：
  - **第一區**（選出 `historical_frequency`，與 `rolling-v2` 相同）：`screening` `1.135`、`recent` `0.981`、`combined` `1.058`；對 `v1/model` 差 `+0.202`（95% 與 Bonferroni 區間皆為 `[-0.038, +0.433]`），對 `v2/hf` 差 `0.000`。
  - **第二區**（選出 `mixed`）：`screening` `0.250`（對 `v1/model` `+0.173`、對 `v2/hf` `+0.096`），但在 `recent` 掉回 `0.115`（對 `v1/model` `0.000`、對 `v2/hf` `-0.038`），`combined` `0.183`（對 `v1/model` 95% 與 Bonferroni 區間 `[0.000, +0.173]`，對 `v2/hf` 95% 區間 `[-0.029, +0.096]`），因後半段未維持領先而未過關。
- **處置結果**：`qualified = true`（兩區 Brier 門檻通過），保留設定檔與 [評估報告](../artifacts/research/rolling-logreg-shrink.json)，並將 `rolling-logreg-shrink` 加入 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols`（目前共 2 個），`published` 維持不變。值得留意的是，兩區在 `screening` 勝出的機率方法皆為未經後處理收縮的 `raw`，表示強 L2 正規化（`C=0.01`）本身已足以壓低過度自信誤差。

### 試驗 #2：`rolling-ewm50-freq`（淘汰，已清理設定檔與報告）

- **假設與改動**：沿用 `rolling-v2` 的八年視窗與 `selection-v1` 模型，僅將 `frequency_source` 從八年等權 `lifetime_rate` 換成指數加權 `ewm_rate_50`，測試加強近期權重能否提升第一、二區命中數。
- **速度與多重檢定**：單期未快取平均耗時 `25.42` 秒（`<= 45s`）；累積試驗數 `2`，`bonferroni_alpha = 0.025`。
- **命中數表現（兩區皆未通過門檻）**：
  - **第一區**（選出 `historical_frequency`）：`screening` `1.058`（對 `v1/model` `+0.115`、對 `v2/hf` `-0.077`）、`recent` `0.769`（對 `v1/model` `0.000`、對 `v2/hf` `-0.212`）、`combined` `0.913`（對 `v1/model` `+0.058`，95% 區間 `[-0.144, +0.260]`，Bonferroni 區間 `[-0.183, +0.288]`；對 `v2/hf` `-0.144`，95% 區間 `[-0.337, +0.048]`）。
  - **第二區**（選出 `mixed`）：`screening` `0.154`（對 `v1/model` `+0.077`、對 `v2/hf` `0.000`）、`recent` `0.077`（對 `v1/model` `-0.038`、對 `v2/hf` `-0.077`）、`combined` `0.115`（對 `v1/model` `+0.019`，95% 區間 `[-0.048, +0.087]`，Bonferroni 區間 `[-0.058, +0.096]`；對 `v2/hf` `-0.038`，95% 區間 `[-0.087, 0.000]`）。
- **Brier 表現（兩區皆未通過門檻）**：因未更換模型與投影，`adjusted` Brier 與 `rolling-v2` 完全相同（第一區 `combined` `0.13455`、Bonferroni 對 `v1/raw` `[-0.00070, +0.00084]`；第二區 `combined` `0.11207`、對 `v1/raw` `[-0.00143, +0.00076]`）。
- **淘汰原因與處置結果**：`qualified = false`。改用 `ewm_rate_50` 在兩區的前後半段皆落後或平手於八年等權 `lifetime_rate`，且對 `v1/model` 在後半段無法維持正差距，顯示追逐近期熱門號反而放大隨機雜訊。已刪除 `configs/experiments/rolling-ewm50-freq.json` 與 `artifacts/research/rolling-ewm50-freq.json`，並保留 [trials.jsonl](../artifacts/research/trials.jsonl) 第 2 筆紀錄。
