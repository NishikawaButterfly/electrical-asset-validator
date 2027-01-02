import { useLanguage } from "../i18n/language";
import type { ValidationResult } from "../types/api";
import {
  clampQualityScore,
  describeRun,
  formatDate,
  formatQualityScore,
} from "../utils/format";
import { describePanelTypes } from "../utils/panelTypes";
import { Decision } from "./Decision";
import { IssueTable } from "./IssueTable";
import { MetricCard } from "./MetricCard";
import {
  DownloadError,
  ReportActions,
  type ReportDownload,
} from "./ReportActions";

/** The run of the same file before a panel type was named from its finding. */
export interface RunBefore {
  type: string;
  qualityScore: number;
  issueCount: number;
}

interface ValidationResultsProps extends ReportDownload {
  result: ValidationResult;
  before?: RunBefore | null;
  /** The panel types that the field already has. */
  namedPanelTypes?: string[];
  /** Given while the file of the result can be validated again. */
  onNamePanelType?: (type: string) => void;
}

export function ValidationResults({
  result,
  downloading,
  downloadError,
  onDownload,
  before = null,
  namedPanelTypes = [],
  onNamePanelType,
}: ValidationResultsProps) {
  const language = useLanguage();
  const { t } = language;
  const score = formatQualityScore(result.quality_score, language);
  const visualScore = clampQualityScore(result.quality_score);

  return (
    <div className="results-stack">
      <section
        className="panel result-overview"
        aria-labelledby="validation-results-title"
      >
        <div className="result-overview__heading">
          <div>
            <p className="eyebrow">{t("result.eyebrow")}</p>
            <h2 id="validation-results-title">
              {/* The name of a file keeps its own direction and the place of a heading. */}
              <bdi>{result.filename}</bdi>
            </h2>
            <p>
              {t("result.completed", {
                date: formatDate(result.created_at, language),
              })}
            </p>
            <p>{describeRun(result, language)}</p>
            <p>{describePanelTypes(result.panel_types, language)}</p>
            {before && (
              <p>
                {language.plural("result.before", before.issueCount, {
                  type: before.type,
                  score: formatQualityScore(before.qualityScore, language),
                })}
              </p>
            )}
          </div>
          <ReportActions downloading={downloading} onDownload={onDownload} />
        </div>

        <DownloadError message={downloadError} />

        <Decision result={result} />

        {/* The score measures quality. It has no word and no colour that would judge it. */}
        <div className="score-layout">
          <article className="score-card">
            <div
              aria-label={t("result.score.spoken", { score })}
              className="score-ring"
              dir="ltr"
              style={{ "--score": `${visualScore * 3.6}deg` } as React.CSSProperties}
            >
              <div>
                <strong>{score}</strong>
                <span>/ 100</span>
              </div>
            </div>
            <div>
              <span className="score-card__label">{t("result.score.label")}</span>
              <p>{t("result.score.text")}</p>
            </div>
          </article>

          <div className="metrics-grid">
            <MetricCard
              hint={language.plural(
                "result.metric.rows.valid",
                result.metrics.valid_rows,
              )}
              label={t("result.metric.rows")}
              value={result.metrics.total_rows}
            />
            <MetricCard
              hint={t("result.metric.errors.hint")}
              label={t("result.metric.errors")}
              tone="negative"
              value={result.metrics.error_count}
            />
            <MetricCard
              hint={t("result.metric.warnings.hint")}
              label={t("result.metric.warnings")}
              tone="warning"
              value={result.metrics.warning_count}
            />
            <MetricCard
              hint={t("result.metric.information.hint")}
              label={t("result.metric.information")}
              tone="info"
              value={result.metrics.info_count}
            />
          </div>
        </div>
      </section>

      <IssueTable
        issueCount={result.metrics.issue_count}
        issues={result.issues}
        issuesTruncated={result.metrics.issues_truncated}
        namedPanelTypes={namedPanelTypes}
        onNamePanelType={onNamePanelType}
      />
    </div>
  );
}
