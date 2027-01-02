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

## 2026-12-12　第二輪探索（試驗 #3～#4）：三年視窗淘汰，淺層 LightGBM 通過機率門檻

基準缺口來自 [walk-forward-v2.json](../artifacts/experiments/walk-forward-v2.json)（截至 `2026-12-10` 共 104 期）：`rolling-v2/adjusted` 的 Brier score 在第一區為 `0.13456`、第二區為 `0.11196`，相較均勻基準 `0.13296`／`0.10938` 仍分別高出 `+0.00159` 與 `+0.00259`；命中數方面，八年等權 `rolling-v2/historical_frequency`（第一區 `1.087` 顆、第二區 `0.154`）高於全期 `forward-v1/historical_frequency`（第一區 `0.981` 顆、第二區 `0.154`）與現役 `forward-v1/model`（`0.875`／`0.096`），而前輪的短半衰期 `ewm_rate_50` 因雜訊過大退步。本輪測試兩個未嘗試的方向：一是將滾動訓練視窗縮短至三年以檢驗中短視窗能否改善命中數，二是將未剪枝隨機森林換成淺層正規化 `lightgbm` 搭配均勻收縮，檢驗非線性樹模型能否在嚴格 Bonferroni 修正下改善 Brier score 並補齊平行候選的模型多樣性。

本次驗證窗口均為 `as_of=2026-12-12`、`eval_start=2025-12-12`、`recent_start=2026-06-15`（`data_through=2026-12-10`），共 104 期（`screening` 52 期、`recent` 52 期，`skipped=0`）。

### 試驗 #3：`rolling-window3y`（淘汰，已清理設定檔與報告）

- **假設與改動**：沿用 `rolling-v2` 的 `selection-v1` 模型、`lifetime_rate` 頻率來源、`rank_weights = [0.5, 0.5]` 與 `capped-simplex` 投影（`shrinkage_alpha = 0.0`），單一變數將 `training_years` 從 `8` 縮短為 `3`（約 312 期），測試中短滾動視窗能否在不重蹈 `ewm_rate_50` 高變異覆轍的前提下提升第一、二區命中數。
- **速度與多重檢定**：單期未快取平均耗時 `10.11` 秒（`<= 45s`）；累積試驗數 `3`，`bonferroni_alpha = 0.0167`。
- **命中數表現（兩區皆未通過門檻）**：
  - **第一區**（選出 `mixed`）：`screening` `1.038`（對 `v1/model` `+0.058`、對 `v2/hf` `-0.154`）、`recent` `0.942`（對 `v1/model` `+0.173`、對 `v2/hf` `-0.038`）、`combined` `0.990`（對 `v1/model` `+0.115`，95% 區間 `[-0.096, +0.327]`，Bonferroni 區間 `[-0.154, +0.375]`；對 `v2/hf` `-0.096`，95% 區間 `[-0.288, +0.106]`）。
  - **第二區**（選出 `mixed`）：`screening` `0.192`（對 `v1/model` `+0.096`、對 `v2/hf` `+0.058`），但 `recent` 跌回 `0.077`（對 `v1/model` `-0.019`、對 `v2/hf` `-0.096`），`combined` `0.135`（對 `v1/model` `+0.038`，95% 區間 `[-0.029, +0.106]`，Bonferroni 區間 `[-0.048, +0.125]`；對 `v2/hf` `-0.019`，95% 區間 `[-0.077, +0.038]`）。
- **Brier 表現（兩區皆未通過門檻）**：未剪枝隨機森林在三年視窗仍過度自信。第一區 `adjusted`：`screening` `0.13438`、`recent` `0.13478`、`combined` `0.13458`（距均勻基準 `+0.00161 > 0.0005`；Bonferroni 區間對 `v1/raw` `[-0.00105, +0.00110]`、對 `v2/adjusted` `[-0.00091, +0.00087]`）。第二區 `adjusted`：`screening` `0.11040`、`recent` `0.11221`、`combined` `0.11130`（距均勻基準 `+0.00193 > 0.0005`；Bonferroni 區間對 `v1/raw` `[-0.00089, +0.00183]`、對 `v2/adjusted` `[-0.00081, +0.00217]`）。
- **淘汰原因與處置結果**：`qualified = false`。縮短至三年視窗後，第一區在前後兩半段均落後八年 `lifetime_rate`，第二區前半段的領先優勢在後半段完全反轉，顯示較少樣本數反而提高估計變異；機率校準亦無顯著改善。已刪除 `configs/experiments/rolling-window3y.json` 與 `artifacts/research/rolling-window3y.json`，並保留 [trials.jsonl](../artifacts/research/trials.jsonl) 第 3 筆紀錄。

### 試驗 #4：`rolling-lgbm-shallow`（通過，納入平行前瞻觀察）

- **假設與改動**：維持八年滾動視窗、`lifetime_rate` 與 `rank_weights = [0.5, 0.5]`，將未剪枝隨機森林換成淺層強正規化 `lightgbm`（`n_estimators=40`、`num_leaves=4`、`learning_rate=0.03`、`min_child_samples=80`，第一區用 `frequency_gap`、第二區用 `frequency`，[selection-lgbm-shallow.json](../configs/experiments/selection-lgbm-shallow.json)），並於 `capped-simplex` 投影後加上均勻收縮（`area1=0.75`、`area2=0.80`，[rolling-lgbm-shallow.json](../configs/experiments/rolling-lgbm-shallow.json)），目標改善兩區 Brier score 並檢驗淺層樹模型的非線性排序表現。
- **速度與多重檢定**：單期未快取平均耗時 `11.67` 秒（`<= 45s`）；累積試驗數 `4`，`bonferroni_alpha = 0.0125`。
- **Brier 表現（兩區皆通過門檻）**：
  - **第一區**（選出 `rolling-lgbm-shallow/adjusted`）：`screening` `0.13300`（比 `v1/raw` 降 `0.00158`、比 `v2/adjusted` 降 `0.00126`）、`recent` `0.13299`（比 `v1/raw` 降 `0.00161`、比 `v2/adjusted` 降 `0.00186`）、`combined` `0.13300`（距均勻基準 `+0.00003 <= 0.0005`）。Bonferroni 區間（`alpha = 0.0125`）：對 `v1/raw` 為 `[+0.00059, +0.00261]`、對 `v2/adjusted` 為 `[+0.00056, +0.00261]`，下界皆大於 `0`。
  - **第二區**（選出 `rolling-lgbm-shallow/raw`）：`screening` `0.10933`（比 `v1/raw` 降 `0.00181`、比 `v2/adjusted` 降 `0.00177`）、`recent` `0.11006`（比 `v1/raw` 降 `0.00229`、比 `v2/adjusted` 降 `0.00276`）、`combined` `0.10970`（距均勻基準 `+0.00032 <= 0.0005`）。Bonferroni 區間（`alpha = 0.0125`）：對 `v1/raw` 為 `[+0.00052, +0.00354]`、對 `v2/adjusted` 為 `[+0.00055, +0.00393]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：兩區在 `screening` 皆由 `historical_frequency` 勝出，與 `rolling-v2` 完全相同（`diff_vs_v2_hf = 0.000`）：
  - **第一區**：`screening` `1.192`、`recent` `0.981`、`combined` `1.087`（對 `v1/model` `+0.212`，95% 區間 `[-0.029, +0.452]`，Bonferroni 區間 `[-0.106, +0.519]`）。
  - **第二區**：`screening` `0.135`、`recent` `0.173`、`combined` `0.154`（對 `v1/model` `+0.058`，95% 區間 `[-0.010, +0.125]`，Bonferroni 區間 `[-0.029, +0.154]`）。
- **處置結果**：`qualified = true`（兩區 Brier 門檻於 `alpha = 0.0125` 下皆通過），保留設定檔與 [評估報告](../artifacts/research/rolling-lgbm-shallow.json)。本次為純設定檔新增且 `parallel_protocols` 原為 2 個，已將 `rolling-lgbm-shallow` 加入 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols`（現滿 3 個：`rolling-v2`、`rolling-logreg-shrink`、`rolling-lgbm-shallow`），`published` 維持不變。值得留意的是，第一區由 `adjusted`（收縮 `0.75`）勝出而第二區由 `raw` 勝出，且整體第二區 Brier（`0.10970`）略高於線性版 `rolling-logreg-shrink`（前輪 `0.10928`），後續可在平行盲測中直接對照線性模型與淺層樹模型的實際前瞻校準穩定度。

## 2026-12-19　第三輪探索（試驗 #5～#6）：剪枝隨機森林與全期羅吉斯迴歸皆通過機率門檻（待審查）

基準缺口來自 [walk-forward-v2.json](../artifacts/experiments/walk-forward-v2.json)（截至 `2026-12-17` 共 105 期）：`rolling-v2/adjusted` 的 Brier score 在第一區為 `0.13456`、第二區為 `0.11212`，相較均勻基準 `0.13296`／`0.10938` 仍分別高出 `+0.00159` 與 `+0.00274`；命中數方面，`rolling-v2/historical_frequency`（第一區 `1.076` 顆、第二區 `0.162`）領先 `forward-v1/model`（`0.867`／`0.095`），而 `forward-v1/historical_frequency` 為第一區 `1.000` 顆、第二區 `0.162`。前兩輪已證實強 L2 `logistic_regression`（#1）與淺層 `lightgbm`（#4）在搭配均勻收縮時可通過 Brier 門檻，並淘汰了短半衰期 `ewm_rate_50`（#2）與三年短視窗（#3）；但尚未獨立驗證「不加均勻收縮、只對原本隨機森林剪枝」能否單獨根治過擬合，以及與三年視窗相反方向的「全期視窗 `"all"`」搭配線性模型是否能進一步壓低 Brier 並改善命中穩定度。

本次驗證窗口均為 `as_of=2026-12-19`、`eval_start=2025-12-19`、`recent_start=2026-06-22`（`data_through=2026-12-17`），共 104 期（`screening` 52 期、`recent` 52 期，`skipped=0`）。

### 試驗 #5：`rolling-rf-pruned`（通過，因 `parallel_protocols` 已滿 3 個註記待審查）

- **假設與改動**：保留 `rolling-v2` 的八年視窗、`lifetime_rate`、`rank_weights = [0.5, 0.5]`、`selection-v1` 特徵集（第一區 `frequency_gap`、第二區 `full`）與零均勻收縮（`shrinkage_alpha = 0.0`），單一改動將隨機森林剪枝為 `max_depth=3`、`min_samples_leaf=80`（[selection-rf-pruned.json](../configs/experiments/selection-rf-pruned.json)、[rolling-rf-pruned.json](../configs/experiments/rolling-rf-pruned.json)），檢驗不依賴後處理均勻收縮是否就能消除隨機森林的過度自信誤差並改善兩區 Brier score。
- **速度與多重檢定**：單期未快取平均耗時 `12.10` 秒（`<= 45s`，較未剪枝隨機森林 #2 的 `25.42` 秒縮短逾半）；累積試驗數 `5`，`bonferroni_alpha = 0.01`。
- **Brier 表現（兩區皆由 `rolling-rf-pruned/adjusted` 勝出並通過門檻）**：
  - **第一區**：`screening` `0.13302`（比 `v1/raw` 降 `0.00150`、比 `v2/adjusted` 降 `0.00105`）、`recent` `0.13310`（比 `v1/raw` 降 `0.00140`、比 `v2/adjusted` 降 `0.00188`）、`combined` `0.13306`（距均勻基準 `+0.00010 <= 0.0005`）。Bonferroni 區間（`alpha = 0.01`）：對 `v1/raw` 為 `[+0.00041, +0.00248]`、對 `v2/adjusted` 為 `[+0.00038, +0.00249]`，下界皆大於 `0`。
  - **第二區**：`screening` `0.10907`（比 `v1/raw` 降 `0.00206`、比 `v2/adjusted` 降 `0.00209`）、`recent` `0.10993`（比 `v1/raw` 降 `0.00248`、比 `v2/adjusted` 降 `0.00319`）、`combined` `0.10950`（距均勻基準 `+0.00013 <= 0.0005`）。Bonferroni 區間（`alpha = 0.01`）：對 `v1/raw` 為 `[+0.00078, +0.00373]`、對 `v2/adjusted` 為 `[+0.00105, +0.00414]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：
  - **第一區**（選出 `historical_frequency`，與 `rolling-v2` 相同）：`screening` `1.192`、`recent` `0.981`、`combined` `1.087`（對 `v1/model` `+0.221`，95% 區間 `[-0.010, +0.462]`，Bonferroni 區間 `[-0.096, +0.529]`；對 `v2/hf` `0.000`）。
  - **第二區**（選出 `model`）：`screening` `0.173`（對 `v1/model` `+0.077`、對 `v2/hf` `+0.038`），但 `recent` 掉到 `0.038`（對 `v1/model` `-0.058`、對 `v2/hf` `-0.154`），`combined` `0.106`（對 `v1/model` `+0.010`，95% 區間 `[-0.058, +0.077]`，Bonferroni 區間 `[-0.077, +0.096]`；對 `v2/hf` `-0.058`，95% 區間 `[-0.125, +0.010]`），後半段反轉失守。
- **處置結果**：`qualified = true`（兩區 Brier 門檻於 `alpha = 0.01` 下皆通過），保留設定檔與 [評估報告](../artifacts/research/rolling-rf-pruned.json)。因 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols` 已滿 3 個，維持 `forward-methods.json`（含 `published`）不變並**註記待審查**。這組結果確認原本隨機森林的過度自信可以直接靠深度與葉節點剪枝搭配 `capped-simplex` 投影解決，不必靠均勻收縮硬拉。

### 試驗 #6：`rolling-logreg-all`（通過，因 `parallel_protocols` 已滿 3 個註記待審查）

- **假設與改動**：沿用試驗 #1 的 [selection-logreg-shrink.json](../configs/experiments/selection-logreg-shrink.json)（強 L2 `logistic_regression`，`C=0.01`）、`lifetime_rate`、`rank_weights = [0.5, 0.5]` 與均勻收縮設定（`area1=0.85`、`area2=0.90`），單一變數將 `training_years` 從 `8` 擴張為全期 `"all"`（[rolling-logreg-all.json](../configs/experiments/rolling-logreg-all.json)），檢驗樣本數倍增能否進一步壓低兩區 Brier 並穩定命中數。
- **速度與多重檢定**：單期未快取平均耗時 `0.91` 秒（`<= 45s`，全期共用特徵矩陣與線性模型大幅降低運算成本）；累積試驗數 `6`，`bonferroni_alpha = 0.0083`。
- **Brier 表現（兩區皆由 `rolling-logreg-all/raw` 勝出並通過門檻）**：
  - **第一區**：`screening` `0.13293`（比 `v1/raw` 降 `0.00159`、比 `v2/adjusted` 降 `0.00114`）、`recent` `0.13301`（比 `v1/raw` 降 `0.00149`、比 `v2/adjusted` 降 `0.00197`）、`combined` `0.13297`（距均勻基準 `+0.00001 <= 0.0005`，為目前各輪第一區最低 Brier）。Bonferroni 區間（`alpha = 0.0083`）：對 `v1/raw` 為 `[+0.00044, +0.00261]`、對 `v2/adjusted` 為 `[+0.00044, +0.00260]`，下界皆大於 `0`。
  - **第二區**：`screening` `0.10934`（比 `v1/raw` 降 `0.00179`、比 `v2/adjusted` 降 `0.00182`）、`recent` `0.10972`（比 `v1/raw` 降 `0.00269`、比 `v2/adjusted` 降 `0.00340`）、`combined` `0.10953`（距均勻基準 `+0.00016 <= 0.0005`）。Bonferroni 區間（`alpha = 0.0083`）：對 `v1/raw` 為 `[+0.00057, +0.00383]`、對 `v2/adjusted` 為 `[+0.00072, +0.00437]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：
  - **第一區**（選出全期 `historical_frequency`）：`screening` `1.173`（對 `v1/model` `+0.192`、對 `v2/hf` `-0.019`）、`recent` `0.827`（對 `v1/model` `+0.077`、對 `v2/hf` `-0.154`）、`combined` `1.000`（對 `v1/model` `+0.135`，95% 區間 `[-0.096, +0.365]`，Bonferroni 區間 `[-0.163, +0.442]`；對 `v2/hf` `-0.087`，95% 區間 `[-0.269, +0.096]`），前後兩段均遜於八年頻率。
  - **第二區**（選出 `mixed`）：`screening` `0.154`（對 `v1/model` `+0.058`、對 `v2/hf` `+0.019`）、`recent` `0.173`（對 `v1/model` `+0.077`、對 `v2/hf` `-0.019`）、`combined` `0.163`（對 `v1/model` `+0.067`，95% 區間 `[-0.019, +0.154]`，Bonferroni 區間 `[-0.048, +0.183]`；對 `v2/hf` `0.000`，95% 區間 `[-0.058, +0.058]`），對 `v1/model` 雖在兩半段都正成長，但 95% 下界微幅跨零且對 `v2/hf` 整體持平未超車。
- **處置結果**：`qualified = true`（兩區 Brier 門檻於 `alpha = 0.0083` 下皆通過），保留設定檔與 [評估報告](../artifacts/research/rolling-logreg-all.json)。因 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols` 已滿 3 個，維持 `forward-methods.json`（含 `published`）不變並**註記待審查**；後續若要替換平行觀察名單，`rolling-logreg-all` 具備極低運算成本（`0.91` 秒／期）與最貼近均勻基準的第一區 Brier（`0.13297`），可作為線性模型的候選替換對象。

## 2026-12-26　第四輪探索（試驗 #7～#8）：全期淺層 LightGBM 通過機率門檻（待審查），偏重頻率混合排序淘汰

基準缺口來自 [walk-forward-v2.json](../artifacts/experiments/walk-forward-v2.json)（截至 `2026-12-24` 共 105 期）：`rolling-v2/adjusted` 的 Brier score 在第一區為 `0.13448`、第二區為 `0.11221`，仍高於均勻基準 `0.13296`／`0.10938` 達 `+0.00152` 與 `+0.00283`；命中數方面，`rolling-v2/historical_frequency`（第一區 `1.076` 顆、第二區 `0.162`）領先 `forward-v1/model`（`0.886`／`0.095`），但等權混合排序 `rolling-v2/mixed`（`1.019`／`0.114`）被未剪枝模型拉低，且前六次試驗均未測試調整 `rank_weights`。另外，第二輪通過的八年淺層 LightGBM（`rolling-lgbm-shallow`，試驗 #4）第二區 Brier 為 `0.10970`（距均勻基準 `+0.00032`）且單期耗時 `11.67` 秒，尚未測試擴張至全期視窗 `"all"` 能否同步改善第二區校準與推論速度。

本次驗證窗口均為 `as_of=2026-12-26`、`eval_start=2025-12-26`、`recent_start=2026-06-29`（`data_through=2026-12-24`），共 104 期（`screening` 52 期、`recent` 52 期，`skipped=0`）。

### 試驗 #7：`rolling-lgbm-all`（通過，因 `parallel_protocols` 已滿 3 個註記待審查）

- **假設與改動**：沿用試驗 #4 的 [selection-lgbm-shallow.json](../configs/experiments/selection-lgbm-shallow.json)（`n_estimators=40`、`num_leaves=4`、`learning_rate=0.03`、`min_child_samples=80`）、`lifetime_rate`、`rank_weights = [0.5, 0.5]` 與均勻收縮（`area1=0.75`、`area2=0.80`），單一變數將 `training_years` 從 `8` 擴張為全期 `"all"`（[rolling-lgbm-all.json](../configs/experiments/rolling-lgbm-all.json)），檢驗樣本數倍增能否拉近非線性樹模型在兩區的 Brier 校準（特別是第二區）並壓低單期耗時。
- **速度與多重檢定**：單期未快取平均耗時 `1.08` 秒（`<= 45s`，較八年版的 `11.67` 秒快十倍以上）；累積試驗數 `7`，`bonferroni_alpha = 0.0071`。
- **Brier 表現（兩區皆由 `rolling-lgbm-all/adjusted` 勝出並通過門檻）**：
  - **第一區**：`screening` `0.13298`（比 `v1/raw` 降 `0.00160`、比 `v2/adjusted` 降 `0.00112`）、`recent` `0.13296`（比 `v1/raw` 降 `0.00142`、比 `v2/adjusted` 降 `0.00198`）、`combined` `0.13297`（距均勻基準 `+0.00001 <= 0.0005`）。Bonferroni 區間（`alpha = 0.0071`）：對 `v1/raw` 為 `[+0.00047, +0.00261]`、對 `v2/adjusted` 為 `[+0.00043, +0.00270]`，下界皆大於 `0`。
  - **第二區**：`screening` `0.10936`（比 `v1/raw` 降 `0.00203`、比 `v2/adjusted` 降 `0.00214`）、`recent` `0.10940`（比 `v1/raw` 降 `0.00277`、比 `v2/adjusted` 降 `0.00351`）、`combined` `0.10938`（距均勻基準 `+0.00001 <= 0.0005`，明顯優於八年版的 `0.10970`）。Bonferroni 區間（`alpha = 0.0071`）：對 `v1/raw` 為 `[+0.00073, +0.00405]`、對 `v2/adjusted` 為 `[+0.00092, +0.00465]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：
  - **第一區**（選出全期 `historical_frequency`）：`screening` `1.192`（對 `v1/model` `+0.212`、對 `v2/hf` `+0.019`），但 `recent` 掉到 `0.846`（對 `v1/model` `+0.058`、對 `v2/hf` `-0.135`），`combined` `1.019`（對 `v1/model` `+0.135`，95% 區間 `[-0.096, +0.365]`，Bonferroni 區間 `[-0.173, +0.462]`；對 `v2/hf` `-0.058`，95% 區間 `[-0.250, +0.135]`）。
  - **第二區**（選出 `model`）：`screening` `0.173`（對 `v1/model` `+0.077`、對 `v2/hf` `+0.038`），但 `recent` 掉到 `0.077`（對 `v1/model` `-0.019`、對 `v2/hf` `-0.115`），`combined` `0.125`（對 `v1/model` `+0.029`，95% 區間 `[-0.058, +0.115]`，Bonferroni 區間 `[-0.077, +0.144]`；對 `v2/hf` `-0.038`，95% 區間 `[-0.125, +0.048]`）。
- **處置結果**：`qualified = true`（兩區 Brier 門檻於 `alpha = 0.0071` 下皆通過），保留設定檔與 [評估報告](../artifacts/research/rolling-lgbm-all.json)。因 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols` 已滿 3 個，維持 `forward-methods.json`（含 `published`）不變並**註記待審查**。與八年版 `rolling-lgbm-shallow` 相比，全期版在兩區皆由 `adjusted` 穩定勝出，第二區 Brier 從 `0.10970` 收斂至 `0.10938`（與均勻基準僅差 `+0.000006`），單期耗時也從 `11.67` 秒降至 `1.08` 秒，後續若調整平行觀察名單可優先考量用來取代 `rolling-lgbm-shallow`。

### 試驗 #8：`rolling-rank-freq80`（淘汰，已清理設定檔與報告）

- **假設與改動**：沿用 `rolling-v2` 的八年視窗、`selection-v1` 模型、`lifetime_rate` 頻率來源與 `shrinkage_alpha = 0.0`，單一變數將 `rank_weights` 從 `[0.5, 0.5]` 改為 `[0.2, 0.8]`（模型排序佔 20%、八年歷史頻率佔 80%），檢驗降低未剪枝模型權重並僅作微調排序能否讓 `mixed` 在第一或第二區命中數超越 `forward-v1/model` 與 `rolling-v2/historical_frequency`。
- **速度與多重檢定**：單期未快取平均耗時 `30.99` 秒（`<= 45s`）；累積試驗數 `8`，`bonferroni_alpha = 0.00625`。
- **命中數表現（兩區皆未通過門檻）**：調降模型權重至 20% 後，`mixed` 在 `screening` 階段仍未能超越純八年頻率，因此兩區皆由 `historical_frequency` 勝出，與 `rolling-v2/historical_frequency` 完全相同（`diff_vs_v2_hf = 0.000`）：
  - **第一區**：`screening` `1.173`（對 `v1/model` `+0.192`）、`recent` `0.981`（對 `v1/model` `+0.192`）、`combined` `1.077`（對 `v1/model` `+0.192`，95% 區間 `[-0.048, +0.433]`，Bonferroni 區間 `[-0.144, +0.519]`；對 `v2/hf` `0.000`）。
  - **第二區**：`screening` `0.135`（對 `v1/model` `+0.038`）、`recent` `0.192`（對 `v1/model` `+0.096`）、`combined` `0.163`（對 `v1/model` `+0.067`，95% 區間 `[0.000, +0.144]`，Bonferroni 區間 `[-0.029, +0.173]`；對 `v2/hf` `0.000`）。
- **Brier 表現（兩區皆未通過門檻）**：因未更換模型與均勻收縮，`adjusted` Brier 與 `rolling-v2` 完全相同：第一區 `screening` `0.13410`、`recent` `0.13495`、`combined` `0.13452`（距均勻基準 `+0.00156 > 0.0005`；Bonferroni 對 `v1/raw` `[-0.00098, +0.00089]`、對 `v2/adjusted` `[0.00000, 0.00000]`）；第二區 `screening` `0.11150`、`recent` `0.11292`、`combined` `0.11221`（距均勻基準 `+0.00284 > 0.0005`；Bonferroni 對 `v1/raw` `[-0.00173, +0.00087]`、對 `v2/adjusted` `[0.00000, 0.00000]`）。
- **淘汰原因與處置結果**：`qualified = false`。即使將模型權重降至 20%，未剪枝隨機森林的排序仍無法在 `screening` 擊敗純八年歷史頻率，未能產生任何超越 `rolling-v2/historical_frequency` 的選號增益，且機率校準無改善。已刪除 `configs/experiments/rolling-rank-freq80.json` 與 `artifacts/research/rolling-rank-freq80.json`，並保留 [trials.jsonl](../artifacts/research/trials.jsonl) 第 8 筆紀錄。

## 2027-01-02　第五輪探索（試驗 #9～#10）：時序情境特徵與十二年視窗皆通過機率門檻（待審查）

基準缺口來自 [walk-forward-v2.json](../artifacts/experiments/walk-forward-v2.json)（截至 `2026-12-31` 共 105 期）：`rolling-v2/adjusted` 的 Brier score 在第一區為 `0.13451`、第二區為 `0.11226`，相較均勻基準 `0.13296`／`0.10938` 仍分別高出 `+0.00155` 與 `+0.00289`；命中數方面，`rolling-v2/historical_frequency`（第一區 `1.057` 顆、第二區 `0.162`）領先全期 `forward-v1/historical_frequency`（`1.000`／`0.162`）與現役 `forward-v1/model`（`0.857`／`0.105`）。前八次試驗均未測試 `temporal_context` 特徵集，也未測試介於八年與全期之間的十二年滾動視窗；本輪針對這兩個尚未覆蓋的軸向各做單一變數驗證。

本次驗證窗口均為 `as_of=2027-01-02`、`eval_start=2026-01-02`、`recent_start=2026-07-06`（`data_through=2026-12-31`），共 104 期（`screening` 52 期、`recent` 52 期，`skipped=0`）。

### 試驗 #9：`rolling-logreg-context`（通過，因 `parallel_protocols` 已滿 3 個註記待審查）

- **假設與改動**：以試驗 #6（`rolling-logreg-all`）為對照基準，維持全期視窗 `"all"`、強 L2 `logistic_regression`（`C=0.01`）、`lifetime_rate`、`rank_weights = [0.5, 0.5]` 與均勻收縮（`area1=0.85`、`area2=0.90`），單一變數將第一、二區特徵集由 `frequency_gap`／`frequency` 全面改為 `temporal_context`（[selection-logreg-context.json](../configs/experiments/selection-logreg-context.json)、[rolling-logreg-context.json](../configs/experiments/rolling-logreg-context.json)），檢驗加入日曆週期、上期統計與近期冷熱指標能否改善線性排序命中數或機率校準。
- **速度與多重檢定**：單期未快取平均耗時 `1.56` 秒（`<= 45s`）；累積試驗數 `9`，`bonferroni_alpha = 0.00556`。
- **Brier 表現（兩區皆由 `rolling-logreg-context/raw` 勝出並通過門檻）**：
  - **第一區**：`screening` `0.13291`（比 `v1/raw` 降 `0.00169`、比 `v2/adjusted` 降 `0.00112`）、`recent` `0.13314`（比 `v1/raw` 降 `0.00140`、比 `v2/adjusted` 降 `0.00179`）、`combined` `0.13302`（距均勻基準 `+0.00006 <= 0.0005`）。Bonferroni 區間（`alpha = 0.00556`）：對 `v1/raw` 為 `[+0.00039, +0.00271]`、對 `v2/adjusted` 為 `[+0.00031, +0.00256]`，下界皆大於 `0`。
  - **第二區**：`screening` `0.10899`（比 `v1/raw` 降 `0.00197`、比 `v2/adjusted` 降 `0.00203`）、`recent` `0.10992`（比 `v1/raw` 降 `0.00242`、比 `v2/adjusted` 降 `0.00338`）、`combined` `0.10945`（距均勻基準 `+0.00008 <= 0.0005`）。Bonferroni 區間（`alpha = 0.00556`）：對 `v1/raw` 為 `[+0.00057, +0.00391]`、對 `v2/adjusted` 為 `[+0.00070, +0.00453]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：加入 `temporal_context` 後，線性模型與混合排序在 `screening` 皆未勝過純全期歷史頻率，兩區均由 `historical_frequency` 出線：
  - **第一區**：`screening` `1.173`（對 `v1/model` `+0.250`、對 `v2/hf` `+0.038`）、`recent` `0.827`（對 `v1/model` `+0.019`、對 `v2/hf` `-0.154`）、`combined` `1.000`（對 `v1/model` `+0.135`，95% 區間 `[-0.087, +0.365]`，Bonferroni 區間 `[-0.192, +0.452]`；對 `v2/hf` `-0.058`，95% 區間 `[-0.240, +0.135]`）。
  - **第二區**：`screening` `0.135`（對 `v1/model` `+0.038`、對 `v2/hf` `0.000`）、`recent` `0.192`（對 `v1/model` `+0.077`、對 `v2/hf` `0.000`）、`combined` `0.163`（對 `v1/model` `+0.058`，95% 區間 `[-0.019, +0.135]`，Bonferroni 區間 `[-0.048, +0.163]`；對 `v2/hf` `0.000`）。
- **處置結果**：`qualified = true`（兩區 Brier 門檻於 `alpha = 0.00556` 下皆通過），保留設定檔與 [評估報告](../artifacts/research/rolling-logreg-context.json)。因 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols` 已滿 3 個，維持 `forward-methods.json`（含 `published`）不變並**註記待審查**。需留意加入 19 項情境特徵後，兩區 `raw` 在 `screening` 略低於均勻基準（`0.13291`／`0.10899`），但 `recent` 漂移幅度反而略大於不含情境特徵的 `rolling-logreg-all`（第一區 `0.13314` 對 `0.13301`，第二區 `0.10992` 對 `0.10972`），顯示額外情境特徵未帶來跨期穩定增益。

### 試驗 #10：`rolling-window12y`（通過，因 `parallel_protocols` 已滿 3 個註記待審查）

- **假設與改動**：沿用試驗 #1 與 #6 的 [selection-logreg-shrink.json](../configs/experiments/selection-logreg-shrink.json)（強 L2 `logistic_regression`，`C=0.01`）、`lifetime_rate`、`rank_weights = [0.5, 0.5]` 與均勻收縮（`area1=0.85`、`area2=0.90`），單一變數將 `training_years` 設為介於八年與全期之間的 `12` 年（約 1,250 期，[rolling-window12y.json](../configs/experiments/rolling-window12y.json)），檢驗中長滾動視窗能否兼顧第一、二區命中表現與低誤差 Brier 校準。
- **速度與多重檢定**：單期未快取平均耗時 `13.89` 秒（`<= 45s`）；累積試驗數 `10`，`bonferroni_alpha = 0.005`。
- **Brier 表現（兩區皆於最嚴格 `alpha = 0.005` 下通過門檻）**：
  - **第一區**（選出 `rolling-window12y/adjusted`）：`screening` `0.13296`（比 `v1/raw` 降 `0.00164`、比 `v2/adjusted` 降 `0.00106`）、`recent` `0.13298`（比 `v1/raw` 降 `0.00157`、比 `v2/adjusted` 降 `0.00196`）、`combined` `0.13297`（距均勻基準 `+0.000006 <= 0.0005`）。Bonferroni 區間（`alpha = 0.005`）：對 `v1/raw` 為 `[+0.00045, +0.00281]`、對 `v2/adjusted` 為 `[+0.00034, +0.00266]`，下界皆大於 `0`。
  - **第二區**（選出 `rolling-window12y/raw`）：`screening` `0.10931`（比 `v1/raw` 降 `0.00165`、比 `v2/adjusted` 降 `0.00171`）、`recent` `0.10948`（比 `v1/raw` 降 `0.00287`、比 `v2/adjusted` 降 `0.00383`）、`combined` `0.10939`（距均勻基準 `+0.000016 <= 0.0005`，後半段漂移明顯小於全期版 `rolling-logreg-all` 的 `0.10972` 與情境版 #9 的 `0.10992`）。Bonferroni 區間（`alpha = 0.005`）：對 `v1/raw` 為 `[+0.00052, +0.00403]`、對 `v2/adjusted` 為 `[+0.00080, +0.00464]`，下界皆大於 `0`。
- **命中數表現（兩區皆未通過門檻）**：兩區皆由十二年 `historical_frequency` 出線：
  - **第一區**：`screening` `1.231`（對 `v1/model` `+0.308`、對 `v2/hf` `+0.096`），但 `recent` 掉回 `0.865`（對 `v1/model` `+0.058`、對 `v2/hf` `-0.115`），`combined` `1.048`（對 `v1/model` `+0.183`，95% 區間 `[-0.029, +0.404]`，Bonferroni 區間 `[-0.125, +0.510]`；對 `v2/hf` `-0.010`，95% 區間 `[-0.173, +0.154]`），介於八年（`1.058`）與全期（`1.000`）之間，未跨過統計門檻。
  - **第二區**：`screening` `0.135`（對 `v1/model` `+0.038`、對 `v2/hf` `0.000`）、`recent` `0.192`（對 `v1/model` `+0.077`、對 `v2/hf` `0.000`）、`combined` `0.163`（對 `v1/model` `+0.058`，95% 區間 `[-0.019, +0.135]`，Bonferroni 區間 `[-0.048, +0.163]`；對 `v2/hf` `0.000`），與八年、全期頻率完全同分。
- **處置結果**：`qualified = true`（兩區 Brier 門檻於 `alpha = 0.005` 下皆通過），保留設定檔與 [評估報告](../artifacts/research/rolling-window12y.json)。因 [forward-methods.json](../configs/experiments/forward-methods.json) 的 `parallel_protocols` 已滿 3 個，維持 `forward-methods.json`（含 `published`）不變並**註記待審查**。與同模型八年版（`rolling-logreg-shrink`，`7.84` 秒／期）及全期版（`rolling-logreg-all`，`0.91` 秒／期）對照，十二年版在兩區 Brier 前後半段漂移最平穩（第一區 `0.13296`／`0.13298`、第二區 `0.10931`／`0.10948`），但單期計算成本較高（`13.89` 秒／期），後續替換平行名單時可與全期版一併權衡校準穩定度與運算耗時。
