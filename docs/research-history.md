# 自主實驗探索紀錄

此紀錄追蹤 `lottery-model-research` 執行的候選模型探索、假設驗證與淘汰結果。

## 驗證規則與防過擬合門檻

1. **雙階段時序切分**：每個候選方案都由 `lottery-ml experiments evaluate-candidate --record-trial` 評估，取近 1 年滾動視窗（`eval_years=1`，約 105 期）按時間中位切分為前半 `screening` 期（約 52 期，挑選該方案最佳子方法）與後半 `recent` 期（約 53 期，獨立時段複驗），合計即完整 1 年（`combined`）。
2. **多重檢定修正**：每次執行會追加至 `artifacts/research/trials.jsonl`，並依累積試驗總數自動套用 Bonferroni 區間修正，避免因大量試誤把隨機波動誤判為預測能力提升。
3. **執行成本上限**：單期未快取預測平均耗時不得超過 45 秒。
4. **晉升流程**：通過雙階段門檻的純設定候選，僅能先納入 `configs/experiments/forward-methods.json` 的 `parallel_protocols` 進行開獎前平行盲測，再交由 `lottery-model-review` 登記 104 期正式前瞻比較；研究軌不得直接改動正式出號版 `published`。
