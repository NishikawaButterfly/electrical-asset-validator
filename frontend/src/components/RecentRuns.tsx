import type { RunSummary } from "../types/api";
import { formatDate, formatQualityScore } from "../utils/format";
import { describePanelTypes } from "../utils/panelTypes";
import { Icon } from "./Icons";

interface RecentRunsProps {
  items: RunSummary[];
  loading: boolean;
  error: string | null;
  openingId: string | null;
  onOpen: (run: RunSummary) => void;
}

function qualityTone(score: number): string {
  if (score >= 90) return "high";
  if (score >= 75) return "medium";
  return "low";
}

function describeFiles(run: RunSummary): string {
  return run.kind === "validation"
    ? run.filename
    : `${run.before_filename} → ${run.after_filename}`;
}

function Outcome({ run }: { run: RunSummary }) {
  if (run.kind === "validation") {
    const issues = run.metrics.issue_count;
    return (
      <>
        <span
          className={`quality-pill quality-pill--${qualityTone(run.quality_score)}`}
        >
          {formatQualityScore(run.quality_score)}
        </span>
        <span>
          {issues.toLocaleString()} {issues === 1 ? "issue" : "issues"}
        </span>
      </>
    );
  }

  const { added, removed, changed } = run.summary;
  const different = added + removed + changed;
  return (
    <>
      <span className="comparison-pill">Comparison</span>
      <span>
        {different === 0
          ? "No differences"
          : `${different.toLocaleString()} ${different === 1 ? "asset differs" : "assets differ"}`}
      </span>
    </>
  );
}

export function RecentRuns({
  items,
  loading,
  error,
  openingId,
  onOpen,
}: RecentRunsProps) {
  return (
    <section className="panel recent-panel" aria-labelledby="recent-title">
      <div className="panel__header recent-header">
        <div>
          <p className="eyebrow">History</p>
          <h2 id="recent-title">Recent runs</h2>
          <p>Reopen an earlier validation or comparison.</p>
        </div>
        <Icon name="clock" />
      </div>

      {loading ? (
        <div className="recent-loading" aria-label="Loading recent runs">
          <span />
          <span />
          <span />
        </div>
      ) : error ? (
        <div className="quiet-state">
          <Icon name="info" />
          <div>
            <strong>History is unavailable</strong>
            <p>{error}</p>
          </div>
        </div>
      ) : items.length === 0 ? (
        <div className="quiet-state">
          <Icon name="file" />
          <div>
            <strong>No runs yet</strong>
            <p>Completed runs will appear here.</p>
          </div>
        </div>
      ) : (
        <div className="recent-list">
          {items.map((run) => (
            <button
              className="recent-item"
              disabled={openingId !== null}
              key={run.id}
              onClick={() => onOpen(run)}
              type="button"
            >
              <span className="recent-item__file">
                <span>
                  <Icon name={run.kind === "validation" ? "file" : "compare"} />
                </span>
                <span>
                  <strong title={describeFiles(run)}>
                    {describeFiles(run)}
                  </strong>
                  <small>{formatDate(run.created_at)}</small>
                  {run.kind === "validation" && (
                    <small>{describePanelTypes(run.panel_types)}</small>
                  )}
                </span>
              </span>
              <span className="recent-item__meta">
                <Outcome run={run} />
                {openingId === run.id ? (
                  <span className="mini-spinner" aria-label="Opening run" />
                ) : (
                  <Icon name="chevron-right" />
                )}
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
