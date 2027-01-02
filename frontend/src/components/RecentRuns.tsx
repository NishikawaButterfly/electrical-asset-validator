import { useLanguage, type PageLanguage, type Said } from "../i18n/language";
import { Sentences } from "../i18n/Sentences";
import type { RunSummary } from "../types/api";
import { formatDate, formatQualityScore } from "../utils/format";
import { describePanelTypes } from "../utils/panelTypes";
import { Icon } from "./Icons";

interface RecentRunsProps {
  items: RunSummary[];
  loading: boolean;
  error: Said | null;
  openingId: string | null;
  onOpen: (run: RunSummary) => void;
}

function qualityTone(score: number): string {
  if (score >= 90) return "high";
  if (score >= 75) return "medium";
  return "low";
}

function describeFiles(run: RunSummary, language: PageLanguage): string {
  return run.kind === "validation"
    ? run.filename
    : language.t("recent.files", {
        before: run.before_filename,
        after: run.after_filename,
      });
}

function Outcome({ run }: { run: RunSummary }) {
  const language = useLanguage();

  if (run.kind === "validation") {
    const issues = run.metrics.issue_count;
    return (
      <>
        <span
          className={`quality-pill quality-pill--${qualityTone(run.quality_score)}`}
        >
          {formatQualityScore(run.quality_score, language)}
        </span>
        <span>{language.plural("recent.issues", issues)}</span>
      </>
    );
  }

  const { added, removed, changed } = run.summary;
  const different = added + removed + changed;
  return (
    <>
      <span className="comparison-pill">{language.t("recent.comparison")}</span>
      <span>
        {different === 0
          ? language.t("recent.same")
          : language.plural("recent.different", different)}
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
  const language = useLanguage();
  const { t } = language;

  return (
    <section className="panel recent-panel" aria-labelledby="recent-title">
      <div className="panel__header recent-header">
        <div>
          <p className="eyebrow">{t("recent.eyebrow")}</p>
          <h2 id="recent-title">{t("recent.title")}</h2>
          <p>{t("recent.text")}</p>
        </div>
        <Icon name="clock" />
      </div>

      {loading ? (
        <div className="recent-loading" aria-label={t("recent.loading")}>
          <span />
          <span />
          <span />
        </div>
      ) : error ? (
        <div className="quiet-state">
          <Icon name="info" />
          <div>
            <strong>{t("recent.unavailable")}</strong>
            <p>
              <Sentences said={[error]} />
            </p>
          </div>
        </div>
      ) : items.length === 0 ? (
        <div className="quiet-state">
          <Icon name="file" />
          <div>
            <strong>{t("recent.empty.title")}</strong>
            <p>{t("recent.empty.text")}</p>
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
                  <strong title={describeFiles(run, language)}>
                    <bdi>{describeFiles(run, language)}</bdi>
                  </strong>
                  <small>
                    <time dateTime={run.created_at}>{formatDate(run.created_at, language)}</time>
                  </small>
                  {run.kind === "validation" && (
                    <small>{describePanelTypes(run.panel_types, language)}</small>
                  )}
                </span>
              </span>
              <span className="recent-item__meta">
                <Outcome run={run} />
                {openingId === run.id ? (
                  <span className="mini-spinner" aria-label={t("recent.opening")} />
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
