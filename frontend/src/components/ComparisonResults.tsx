import { useState } from "react";
import { useLanguage, type TextKey } from "../i18n/language";
import type { ComparisonResult } from "../types/api";
import { describeRun, formatDate, visible } from "../utils/format";
import { Icon } from "./Icons";
import { MetricCard } from "./MetricCard";
import {
  DownloadError,
  ReportActions,
  type ReportDownload,
} from "./ReportActions";

type ChangeView = "changed" | "added" | "removed";

interface ComparisonResultsProps extends ReportDownload {
  result: ComparisonResult;
}

// The page names the kinds of change itself: the API gives three lists.
const TAB_NAMES: Record<ChangeView, TextKey> = {
  changed: "changes.tab.changed",
  added: "changes.tab.added",
  removed: "changes.tab.removed",
};
const KIND_NAMES: Record<"added" | "removed", TextKey> = {
  added: "changes.kind.added",
  removed: "changes.kind.removed",
};
const EMPTY_TITLES: Record<ChangeView, TextKey> = {
  changed: "changes.empty.changed",
  added: "changes.empty.added",
  removed: "changes.empty.removed",
};

/** A value of a register as it is, or the words of the page for one that is empty. */
function ChangedValue({ value }: { value: string | number | boolean | null }) {
  const { t } = useLanguage();

  if (value === null || value === "") return t("changes.value.empty");
  return <span dir="auto">{visible(String(value))}</span>;
}

export function ComparisonResults({
  result,
  downloading,
  downloadError,
  onDownload,
}: ComparisonResultsProps) {
  const language = useLanguage();
  const { t } = language;
  const [view, setView] = useState<ChangeView>("changed");

  return (
    <div className="results-stack">
      <section className="panel" aria-labelledby="comparison-results-title">
        <div className="panel__header">
          <div>
            <p className="eyebrow">{t("comparison.eyebrow")}</p>
            <h2 id="comparison-results-title">{t("comparison.title")}</h2>
            <div className="revision-pair" aria-label={t("comparison.files.label")}>
              <span dir="auto" title={result.before_filename}>
                {result.before_filename}
              </span>
              <Icon name="arrow-right" />
              <span dir="auto" title={result.after_filename}>
                {result.after_filename}
              </span>
            </div>
            <p>
              {t("comparison.compared", {
                date: formatDate(result.created_at, language),
              })}
            </p>
            <p>{describeRun(result, language)}</p>
          </div>
          <ReportActions downloading={downloading} onDownload={onDownload} />
        </div>

        <DownloadError message={downloadError} />

        <div className="comparison-metrics">
          <MetricCard
            hint={t("comparison.metric.added.hint")}
            label={t("comparison.metric.added")}
            tone="positive"
            value={result.summary.added}
          />
          <MetricCard
            hint={t("comparison.metric.removed.hint")}
            label={t("comparison.metric.removed")}
            tone="negative"
            value={result.summary.removed}
          />
          <MetricCard
            hint={t("comparison.metric.changed.hint")}
            label={t("comparison.metric.changed")}
            tone="warning"
            value={result.summary.changed}
          />
          <MetricCard
            hint={t("comparison.metric.unchanged.hint")}
            label={t("comparison.metric.unchanged")}
            value={result.summary.unchanged}
          />
        </div>
      </section>

      <section className="panel comparison-details" aria-labelledby="changes-title">
        <div className="panel__header">
          <div>
            <p className="eyebrow">{t("changes.eyebrow")}</p>
            <h2 id="changes-title">{t("changes.title")}</h2>
            <p>{t("changes.text")}</p>
          </div>
        </div>

        <div
          className="change-tabs"
          role="tablist"
          aria-label={t("changes.tabs.label")}
        >
          {(["changed", "added", "removed"] as const).map((category) => (
            <button
              aria-controls={`change-panel-${category}`}
              aria-selected={view === category}
              className={view === category ? "change-tab change-tab--active" : "change-tab"}
              id={`change-tab-${category}`}
              key={category}
              onClick={() => setView(category)}
              role="tab"
              type="button"
            >
              {t(TAB_NAMES[category])}
              <span>{language.number(result.summary[category])}</span>
            </button>
          ))}
        </div>

        <div
          aria-labelledby={`change-tab-${view}`}
          className="change-panel"
          id={`change-panel-${view}`}
          role="tabpanel"
        >
          {view === "changed" &&
            (result.changed.length > 0 ? (
              <div className="changed-list">
                {result.changed.map((asset) => (
                  <article className="changed-asset" key={asset.asset_tag}>
                    <header>
                      <span>{t("changes.asset")}</span>
                      <strong dir="auto">{asset.asset_tag}</strong>
                      <span className="count-badge">
                        {language.plural("changes.fields", asset.changes.length)}
                      </span>
                    </header>
                    <div className="table-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>{t("changes.column.field")}</th>
                            <th>{t("changes.column.before")}</th>
                            <th aria-label={t("changes.column.direction")} />
                            <th>{t("changes.column.after")}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {asset.changes.map((change, index) => (
                            <tr key={`${change.field}-${index}`}>
                              <td>
                                {/* A field is an identifier. */}
                                <code dir="ltr">{change.field}</code>
                              </td>
                              <td className="diff-value diff-value--before">
                                <ChangedValue value={change.before} />
                              </td>
                              <td className="diff-arrow">
                                <Icon name="arrow-right" />
                              </td>
                              <td className="diff-value diff-value--after">
                                <ChangedValue value={change.after} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <ChangeEmpty view="changed" />
            ))}

          {view === "added" &&
            (result.added.length > 0 ? (
              <AssetChangeTable assets={result.added} kind="added" />
            ) : (
              <ChangeEmpty view="added" />
            ))}

          {view === "removed" &&
            (result.removed.length > 0 ? (
              <AssetChangeTable assets={result.removed} kind="removed" />
            ) : (
              <ChangeEmpty view="removed" />
            ))}
        </div>
      </section>
    </div>
  );
}

function AssetChangeTable({
  assets,
  kind,
}: {
  assets: ComparisonResult["added"];
  kind: "added" | "removed";
}) {
  const language = useLanguage();
  const { t } = language;

  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>{t("changes.column.tag")}</th>
            <th>{t("changes.column.row")}</th>
            <th>{t("changes.column.status")}</th>
          </tr>
        </thead>
        <tbody>
          {assets.map((asset, index) => (
            <tr key={`${asset.asset_tag}-${asset.row}-${index}`}>
              <td>
                <strong className="asset-tag" dir="auto">
                  {asset.asset_tag}
                </strong>
              </td>
              <td>{asset.row}</td>
              <td>
                <span className={`change-badge change-badge--${kind}`}>
                  {t(KIND_NAMES[kind])}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ChangeEmpty({ view }: { view: ChangeView }) {
  const { t } = useLanguage();

  return (
    <div className="table-empty">
      <span>
        <Icon name="check" />
      </span>
      <strong>{t(EMPTY_TITLES[view])}</strong>
      <p>{t("changes.empty.text")}</p>
    </div>
  );
}
