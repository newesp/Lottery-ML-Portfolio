---
name: lottery-model-research
description: Autonomously formulate, configure, and validate candidate Lottery-ML-Portfolio prediction protocols on chronological screening and recent splits with multiple-testing guards. Use for autonomous candidate research, probability calibration, feature/window/model hypothesis testing, and shadow challenger discovery.
---

# 威力彩自主實驗探索

在隔離的實驗工作區內提出可證偽假設、撰寫宣告式候選設定，並透過防過擬合雙階段驗證工具評估是否將挑戰者送入平行前瞻觀察。執行所有 CLI 指令時，以工作區 `src` 作為 `PYTHONPATH`。

## 第一步：盤點現況與已測紀錄

讀取以下檔案，找出具體可量化的弱點，並列出已經試過的所有假設以免重複：

1. `docs/research-history.md` 與 `artifacts/research/trials.jsonl`（確認已測試次數與失敗原因）。
2. `docs/model-review-history.md` 與 `configs/experiments/forward-methods.json`（確認現役版、`parallel_protocols` 數量與現有分數差距）。
3. `artifacts/experiments/walk-forward-v2.json`（確認第一、二區命中數與 Brier score 相對均勻基準 `0.13296` / `0.10938` 的差距）。

## 第二步：提出可證偽假設（每次最多 2 個）

在建立任何檔案前先寫清楚最多 2 個互不重複的假設，每個假設必須寫明：

- 單一改變的機制或變數（例如：均勻收縮權重 `shrinkage_alpha` 搭配 L2 正規化 `logistic_regression`、調整 `ewm_rate_*` 半衰期、變更 `training_years` 視窗為 `3` 或 `"all"`、調整 `rank_weights`、改用淺層 `lightgbm`）。
- 目標區域（`area1` 或 `area2`）與主指標（`hits` 或 `brier`）。
- 預期效果與放棄門檻。

## 第三步：撰寫宣告式候選設定

優先透過宣告式 JSON 實驗設定驗證假設，避免不必要地改動 Python 程式碼：

1. 建立 `configs/experiments/rolling-<slug>.json`（`schema_version: 2`），包含 `protocol_id`、`hypothesis`、`training_years`（`1..20` 或 `"all"`）、`report_years`、`selection`、`features`、`rank_weights`、`frequency_source`、`projection`（`"capped-simplex"` 或 `"uniform"`）與 `shrinkage_alpha`（浮點數或 `{area1, area2}`）。
2. 若更換模型或超參數，建立 `configs/experiments/selection-<slug>.json`（`schema_version: "2.0.0"`），模型限 `logistic_regression`、`random_forest`、`lightgbm`，特徵集限 `frequency`、`frequency_gap`、`temporal_context`、`full`。
3. 禁止修改受版本指紋鎖定的檔案：`src/lottery_ml/features/builder.py`、`src/lottery_ml/features/schema.py`、`src/lottery_ml/models/pipelines.py`、`src/lottery_ml/evaluation/ranking.py`、`src/lottery_ml/forward/predict.py`，以及 `src/lottery_ml/experiments/rolling.py` 中的 `RollingProtocol` 與 `project`、`years_before`。禁止刪除或覆寫 `artifacts/forward/ledger.jsonl` 與 `artifacts/forward/v2/` 的歷史登記紀錄。

## 第四步：執行雙階段防過擬合驗證

對每個候選執行單一權威驗證指令：

```text
python -m lottery_ml.cli experiments evaluate-candidate --protocol rolling-<slug> --record-trial
```

該指令會自動：

- 取近 1 年滾動視窗（`eval_years=1`，約 105 期）按時間中位切分，前半 `screening`（約 52 期）挑選表現最佳的選號與機率方法，後半 `recent`（約 53 期）驗證跨時段穩定性。
- 依 `artifacts/research/trials.jsonl` 累積實驗總數做 Bonferroni 多重檢定修正。
- 實測單期預測耗時，檢查是否符合 `<= 45s/draw` 上限。
- 將本次實驗結果追加寫入 `artifacts/research/trials.jsonl`。

## 第五步：依判定結果處理產物與紀錄

嚴格依照 `artifacts/research/rolling-<slug>.json` 的 `qualified` 布林值處理檔案：

1. **`qualified == false`（未通過）**：
   - 刪除本次未通過的 `configs/experiments/rolling-<slug>.json`、新建立的 `configs/experiments/selection-<slug>.json`（若有），以及 `artifacts/research/rolling-<slug>.json`。
   - **保留** `artifacts/research/trials.jsonl` 的追加紀錄，不可回溯刪除。
   - 在 `docs/research-history.md` 記錄本次假設、`screening` / `recent` / `combined` 數據、Bonferroni 區間、單期耗時及淘汰原因。
2. **`qualified == true`（通過雙階段門檻）**：
   - 保留勝出的設定檔與 `artifacts/research/rolling-<slug>.json`。
   - 若本次只新增設定檔且 `configs/experiments/forward-methods.json` 的 `parallel_protocols` 少於 3 個，將 `rolling-<slug>` 加入 `parallel_protocols` 進入平行前瞻觀察。**絕對不可修改 `published`**。
   - 若 `parallel_protocols` 已滿 3 個，或本次動到 `src/` 與 `tests/` 程式碼，維持 `forward-methods.json` 不變並在 `docs/research-history.md` 註記待審查。

## 第六步：品質驗證與結案回報

結束前執行以下三個指令並確認全數退出碼為 `0`：

1. `python -m pytest -q`
2. `python -m ruff check .`
3. `python -m mypy src/lottery_ml`

依 `E:/Leo/Projects/speak-human-tw/SKILL.md` 的非互動模式用繁體中文回報本次測試的假設、各階段實測數據、是否通過門檻與保留／清理結果。
