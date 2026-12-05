---
name: lottery-model-review
description: 定期評估 Lottery-ML-Portfolio 的選號與機率預測，比較現役、候選及封存方案；自動補齊前瞻正式比較登記並執行滿期換版決定。
---

# 威力彩模型評估

先讀專案根目錄的 `docs/model-review-history.md`、`docs/research-history.md`、`configs/experiments/forward-methods.json` 與 `artifacts/forward/v2/summary.json`，確認各區現役、候選、封存清單、上次資料截止期與進行中的正式比較。近八年訓練與驗證規則見 `docs/specs/rolling-eight-year-validation.md`。

在 Windows 本機執行專案 CLI 時，以工作區 `src` 為 `PYTHONPATH` 執行 `python -m lottery_ml.cli ...`。

## 每輪檢查

1. 依台北日期記錄報表日、資料最新期、帳本截止期、已結算與待結算期數。檢查快照、版本、登記時間、預測對應的實際開獎日及命中數。列出漏登、逾時、重複與勘誤。禁止刪改既有 `artifacts/forward/ledger.jsonl` 或已發布的 `entries`、`missed`、`plans`、`decisions`、`publications`。
2. 歷史比較使用相同目標期、資料快照及計分規則。開獎前已登記的共同期數才用來決定換版。
3. 各區分開對同一期計算「候選命中數減現役命中數」。第一區報平均每期多中幾個，第二區報各自命中幾期、共同分母及命中率差，並附均勻選號理論平均。比較機率時取每期全區號碼的 Brier score，差值用現役減候選，正值代表候選較好。缺完整分數時標「無法評估」。
4. 檢查 `artifacts/forward/v2/summary.json` 的 `comparisons` 與 `configs/experiments/forward-methods.json` 的 `parallel_protocols`、`published`。

## 自動登記與執行換版決定

1. **補齊未啟動的正式命中比較**：檢查 `area1` 與 `area2` 是否各有狀態為 `collecting` 的 `hits` 比較。若缺任一區，找出最早尚未出號、尚未被 `artifacts/forward/ledger.jsonl` 或 `artifacts/forward/v2/entries/*/*.json` 登記且未逾截止時間的未來開獎日作為 `--first`，立即執行 `python -m lottery_ml.cli forward register-comparison` 啟動對決（預設 `--count 104 --margin 0.0`）：
   - 若無較新的已通過研究候選，第一區登記 `--id area1-v2-hf-round1 --area area1 --metric hits --incumbent forward-v1/model --candidate rolling-v2/historical_frequency`，第二區登記 `--id area2-v2-hf-round1 --area area2 --metric hits --incumbent forward-v1/model --candidate rolling-v2/historical_frequency`。
   - 若 `parallel_protocols` 中已有在 `docs/research-history.md` 標記通過 `brier` 門檻的候選方案 `<proto>`，且 `area2` 尚未有進行中的 `brier` 比較（`forward-v1/raw` 在第二區具完整 8 顆球機率分數），補登 `--id area2-<proto>-brier-round1 --area area2 --metric brier --incumbent forward-v1/raw --candidate <proto>/adjusted`。
   - 登記完成後執行 `python -m lottery_ml.cli forward summarize-v2` 重建摘要。
2. **執行滿期（104／104）決定**：每場比較只在登記後最早 **104 個雙方都事前出號且已結算的共同期數**滿額後判定一次（95% 逐期配對 bootstrap，10,000 次，seed 2026）。若 `summary.json` 顯示比較已結案且 `exclusions_require_review` 為 `false`：
   - `promote`：對 `hits` 比較，更新 `configs/experiments/forward-methods.json` 的 `published[area]` 為勝出的 `candidate`。
   - `archive`：記錄封存決定；若無 `published` 欄位與進行中比較仍引用該協定，將它從 `parallel_protocols` 移除。
   - `retain`：保留現役並結案，讓後續已通過研究篩選的挑戰者接棒登記。
   - 若 `exclusions_require_review` 為 `true`，保持 `published` 不動，在紀錄中註明須人工覆核排除期數。

## 留下紀錄與驗證

每次有新結算證據、新登記的正式比較或新換版決定時，將日期、資料識別、各區現役與候選、證據類型、共同期數、效果差與區間、門檻、決定、理由及下一次判定條件追加到 `docs/model-review-history.md`。若全部輸入、比較進度與上次相同且沒有新行動，不追加重複段落。

結束前在工作區執行 `python -m pytest -q`、`python -m ruff check .` 與 `python -m mypy src/lottery_ml`，確認全數通過。最後用繁體中文先說明本次留誰與執行了哪些登記／切換動作，再列證據與下次觀察條件。
