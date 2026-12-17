"use client";

import { useMemo, useState } from "react";
import { NumberBall } from "../components/NumberBall";
import type { ForwardEntry } from "../lib/forward";

const PAGE_SIZE = 10;

function AuditBallGrid({
  area1,
  area2,
  actualA1,
  actualA2,
  highlightHits = true,
}: {
  area1: number[];
  area2: number | null;
  actualA1?: number[];
  actualA2?: number | null;
  highlightHits?: boolean;
}) {
  return (
    <div className="audit-ball-layout">
      <div className="audit-ball-area1">
        {area1.map((n) => (
          <NumberBall
            key={n}
            number={n}
            area="area1"
            isHit={highlightHits && actualA1 ? actualA1.includes(n) : false}
            size="sm"
          />
        ))}
      </div>
      {area2 !== null && (
        <div className="audit-ball-area2">
          <span className="ball-sep" aria-hidden="true">
            +
          </span>
          <NumberBall
            number={area2}
            area="area2"
            isHit={
              highlightHits &&
              actualA2 !== undefined &&
              actualA2 !== null &&
              actualA2 === area2
            }
            size="sm"
          />
        </div>
      )}
    </div>
  );
}

function AuditHitsTag({
  hits,
}: {
  hits: { area1: number; area2: number } | null | undefined;
}) {
  if (!hits) {
    return <span className="muted">—</span>;
  }
  return (
    <span className="hits-tag">
      第一區 <b>{hits.area1}</b> 顆
      <br />
      第二區 <b>{hits.area2}</b> 顆
    </span>
  );
}

export function ForwardAuditTable({ entries }: { entries: ForwardEntry[] }) {
  const [page, setPage] = useState(1);

  const sorted = useMemo(
    () =>
      [...entries].sort(
        (a, b) =>
          b.assumed_target_date.localeCompare(a.assumed_target_date) ||
          b.cutoff_draw_id.localeCompare(a.cutoff_draw_id)
      ),
    [entries]
  );

  if (sorted.length === 0) {
    return <p className="muted">目前尚無歷史盲測紀錄。</p>;
  }

  const totalPages = Math.max(1, Math.ceil(sorted.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages);
  const startIdx = (currentPage - 1) * PAGE_SIZE;
  const pageItems = sorted.slice(startIdx, startIdx + PAGE_SIZE);
  const startNum = startIdx + 1;
  const endNum = startIdx + pageItems.length;

  return (
    <div className="audit-table-wrap">
      <div className="table-scroll">
        <table className="lab-table audit-table">
          <thead>
            <tr>
              <th scope="col">目標開獎日</th>
              <th scope="col">狀態</th>
              <th scope="col">實際開獎號碼</th>
              <th scope="col">模型預測選號</th>
              <th scope="col">模型命中</th>
              <th scope="col">歷史頻率選號</th>
              <th scope="col">歷史頻率命中</th>
              <th scope="col">混合選號</th>
              <th scope="col">混合選號命中</th>
            </tr>
          </thead>
          <tbody>
            {pageItems.map((entry) => {
              const actualA1 = entry.actual ? entry.actual.area1 : [];
              const actualA2 = entry.actual ? entry.actual.area2 : null;
              const isResolved = entry.status === "resolved";

              return (
                <tr
                  key={entry.cutoff_draw_id}
                  className={isResolved ? "resolved-row" : "pending-row"}
                >
                  <td data-label="目標開獎日" className="audit-date-cell">
                    <div className="audit-date-content">
                      <strong>{entry.assumed_target_date}</strong>
                      {!entry.target_date_matched && (
                        <span className="audit-warning-text">
                          （實際開獎日 {entry.target_draw_id}）
                        </span>
                      )}
                      {entry.input_data_changed && (
                        <span className="audit-warning-text">
                          （歷史資料曾修正）
                        </span>
                      )}
                    </div>
                  </td>
                  <td data-label="狀態" className="audit-status-cell">
                    <span
                      className={`status-pill ${isResolved ? "resolved" : "pending"}`}
                    >
                      {isResolved ? "已開獎結算" : "待開獎"}
                    </span>
                  </td>
                  <td data-label="實際開獎號碼" className="audit-ball-col">
                    {entry.actual ? (
                      <AuditBallGrid
                        area1={actualA1}
                        area2={actualA2}
                        highlightHits={false}
                      />
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td data-label="模型預測選號" className="audit-ball-col">
                    <AuditBallGrid
                      area1={entry.picks.model.area1}
                      area2={entry.picks.model.area2[0]}
                      actualA1={actualA1}
                      actualA2={actualA2}
                    />
                  </td>
                  <td data-label="模型命中">
                    <AuditHitsTag hits={entry.hits?.model} />
                  </td>
                  <td data-label="歷史頻率選號" className="audit-ball-col">
                    <AuditBallGrid
                      area1={entry.picks.historical_frequency.area1}
                      area2={entry.picks.historical_frequency.area2[0]}
                      actualA1={actualA1}
                      actualA2={actualA2}
                    />
                  </td>
                  <td data-label="歷史頻率命中">
                    <AuditHitsTag hits={entry.hits?.historical_frequency} />
                  </td>
                  <td data-label="混合選號" className="audit-ball-col">
                    {entry.picks.mixed ? (
                      <AuditBallGrid
                        area1={entry.picks.mixed.area1}
                        area2={entry.picks.mixed.area2[0]}
                        actualA1={actualA1}
                        actualA2={actualA2}
                      />
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td data-label="混合選號命中">
                    <AuditHitsTag hits={entry.hits?.mixed} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="audit-pagination" role="navigation" aria-label="盲測紀錄分頁">
        <span className="audit-pagination-meta">
          顯示第 {startNum}–{endNum} 筆，共 {sorted.length} 筆（依目標開獎日由新到舊，每頁 {PAGE_SIZE} 筆）
        </span>
        {totalPages > 1 && (
          <div className="audit-pagination-controls">
            <button
              type="button"
              className="audit-page-btn"
              disabled={currentPage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              上一頁
            </button>
            <span className="audit-page-indicator">
              第 {currentPage}／{totalPages} 頁
            </span>
            <button
              type="button"
              className="audit-page-btn"
              disabled={currentPage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              下一頁
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
