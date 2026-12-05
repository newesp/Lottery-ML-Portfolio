# 雙軌自主探索與前瞻換版治理規格

實作規格 · 2026-12-05

## 目標與分層

系統將模型迭代拆分為「自主實驗探索軌（Research）」與「前瞻換版裁判軌（Review）」。探索軌負責在隔離工作區內提出假設並篩選候選；裁判軌負責在開獎前登記正式比較、累積 104 個共同結算期數並執行換版決定。

- **專案內（`Lottery-ML-Portfolio`）**：保存宣告式候選協定、雙階段評估器、技能檔（`.agents/skills/lottery-model-research/` 與 `.agents/skills/lottery-model-review/`）及試驗與換版紀錄（`docs/research-history.md`、`docs/model-review-history.md`）。
- **本機排程外殼（`E:\Leo\Projects\auto-update`）**：負責拉取 `origin/main`、在獨立 git worktree 中執行模型代理、驗證不可變帳本與測試閘門，並將結果推回 `main` 或開立 PR。

## 宣告式候選協定（`CandidateProtocol`）

為避免探索新方案時改動既有 `forward-v1` 與 `rolling-v2` 的程式指紋（`code_sha256`），`src/lottery_ml/experiments/candidates.py` 提供 `schema_version: 2` 的宣告式協定：

- **設定位置**：`configs/experiments/rolling-<slug>.json` 搭配 `schema_version: "2.0.0"` 的選型檔。
- **可調整參數**：`training_years`（`1..20` 或 `"all"`）、`selection`（`logistic_regression`、`random_forest`、`lightgbm` 與特徵組）、`rank_weights`、`frequency_source`（`lifetime_rate`、`rolling_rate_*`、`ewm_rate_*`）、`projection`（`capped-simplex` 或 `uniform`）與 `shrinkage_alpha`（均勻收縮權重）。
- **雜湊不變性**：受指紋鎖定的核心檔案（`features/builder.py`、`features/schema.py`、`models/pipelines.py`、`evaluation/ranking.py`、`forward/predict.py` 及 `RollingProtocol` 核心方法）在探索流程中禁止修改。

## 防過擬合雙階段驗證（`evaluate-candidate`）

執行指令：

```text
lottery-ml experiments evaluate-candidate --protocol rolling-<slug> --record-trial
```

驗證流程包含三道閘門：

1. **時序中位切分**：取近 1 年開獎資料（`eval_years=1`，約 105 期）按時間中位拆為前半 `screening`（挑選該候選最佳選號與機率子方法）與後半 `recent`（獨立時段複驗），每段至少須達 20 期。
2. **多重檢定修正**：`--record-trial` 會將試驗結果追加至 `artifacts/research/trials.jsonl`，並依累積試驗總數自動套用 Bonferroni 修正水準（`0.05 / N`）計算逐期配對 bootstrap（10,000 次、seed `2026`）區間。
   - 命中數門檻：前後半段平均命中數皆須優於 `forward-v1/model`、不劣於 `rolling-v2/historical_frequency`，且全期 95% 區間下界 `>= 0`、Bonferroni 區間下界 `> -0.05`。
   - 機率 Brier score 門檻：前後半段皆須同時優於 `forward-v1/raw` 與 `rolling-v2/adjusted`，全期 Bonferroni 區間下界 `> 0`，且全期 Brier score 不得劣於均勻基準超過 `0.0005`。
3. **執行成本上限**：單期未快取預測平均耗時須 `<= 45` 秒。

## 晉升與前瞻治理規則

- **淘汰清理**：未通過門檻的候選須刪除該次新增的設定檔與 `artifacts/research/rolling-<slug>.json`，但必須保留 `artifacts/research/trials.jsonl` 的失敗試驗紀錄與 `docs/research-history.md` 摘要。
- **影子平行觀察**：通過門檻的純設定候選可加入 `configs/experiments/forward-methods.json` 的 `parallel_protocols`（上限 3 個），參與每週二、五開獎前登記，但探索軌不得改動正式出號版 `published`。
- **正式換版**：裁判軌確認各區尚無進行中的正式比較時，透過 `forward register-comparison` 啟動對決（預設 `--count 104 --margin 0.0`），並於集滿 104 個開獎前共同結算期數後依結果執行 `promote`、`retain` 或 `archive`。
