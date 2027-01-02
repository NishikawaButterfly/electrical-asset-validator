import { useMemo, useState } from "react";
import { useLanguage, type PageLanguage, type TextKey } from "../i18n/language";
import type { IssueSeverity, ValidationIssue } from "../types/api";
import { panelTypeKey, unnamedPanelType } from "../utils/panelTypes";
import { Icon } from "./Icons";

const PAGE_SIZE = 15;
type SeverityFilter = "all" | IssueSeverity;
// A finding of these rules can be without a value: it is about a value that is
// missing, about the whole file, or about a panel type that cannot be named.
// The backend has the same list in services/finding_value.py.
const RULES_WITHOUT_VALUE = new Set([
  "MISSING_COLUMN",
  "REQUIRED_FIELD",
  "MISSING_PANEL_REFERENCE",
  "MISSING_CIRCUIT_REFERENCE",
  "UNNAMED_PANEL_TYPE",
  "TYPO_CHECK_INCOMPLETE",
  "FINDING_LIMIT_REACHED",
]);
// The name of a severity in the language of the page. The API gives the code, and a code that
// the page does not know is shown as it came.
const SEVERITY_NAMES: Readonly<Record<string, TextKey>> = {
  error: "severity.error",
  warning: "severity.warning",
  info: "severity.info",
};

interface IssueTableProps {
  issueCount: number;
  issues: ValidationIssue[];
  issuesTruncated: boolean;
  namedPanelTypes?: string[];
  onNamePanelType?: (type: string) => void;
}

/** Whether a finding has the text, in the word that the page shows for its severity as well. */
function includesSearch(
  issue: ValidationIssue,
  severityName: string,
  search: string,
): boolean {
  const searchable = [
    severityName,
    issue.severity,
    issue.rule,
    issue.row,
    issue.asset_tag,
    issue.field,
    issue.value,
    issue.message,
    issue.suggestion,
  ]
    .filter((value) => value !== null)
    .join(" ")
    .toLowerCase();

  return searchable.includes(search);
}

function severityName(severity: string, language: PageLanguage): string {
  return severity in SEVERITY_NAMES ? language.t(SEVERITY_NAMES[severity]) : severity;
}

function IssueValue({ issue }: { issue: ValidationIssue }) {
  const { t } = useLanguage();

  if (issue.value !== null) {
    // A value of the register, as the file has it.
    return (
      <span className="issue-value" dir="auto">
        {issue.value}
      </span>
    );
  }
  return (
    <em className="issue-value--missing">
      {RULES_WITHOUT_VALUE.has(issue.rule)
        ? t("findings.value.none")
        : t("findings.value.unrecorded")}
    </em>
  );
}

/**
 * The button that names the type of a finding as a panel type. The type is a value of the
 * register inside a sentence of the page, so it has an element of its own that keeps its
 * direction. The sentence is one element, because the button is a flex container and makes a
 * box of every child.
 */
function NamePanelType({ type, onName }: { type: string; onName: () => void }) {
  const language = useLanguage();

  return (
    <button
      className="button button--secondary button--small panel-type-action"
      onClick={onName}
      type="button"
    >
      <span>
        {language.pieces("findings.name.panelType").map((piece, index) =>
          "text" in piece ? piece.text : <bdi key={index}>{type}</bdi>,
        )}
      </span>
    </button>
  );
}

export function IssueTable({
  issueCount,
  issues,
  issuesTruncated,
  namedPanelTypes = [],
  onNamePanelType,
}: IssueTableProps) {
  const language = useLanguage();
  const { t } = language;
  const named = new Set(namedPanelTypes.map(panelTypeKey));
  // The type of a finding that can be named and that the field does not have.
  const nameable = (issue: ValidationIssue) => {
    const type = onNamePanelType ? unnamedPanelType(issue) : null;
    return type !== null && !named.has(panelTypeKey(type)) ? type : null;
  };
  const [search, setSearch] = useState("");
  const [severity, setSeverity] = useState<SeverityFilter>("all");
  const [page, setPage] = useState(1);

  const filteredIssues = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();
    return issues.filter(
      (issue) =>
        (severity === "all" || issue.severity === severity) &&
        (!normalizedSearch ||
          includesSearch(issue, severityName(issue.severity, language), normalizedSearch)),
    );
  }, [issues, language, search, severity]);

  const pageCount = Math.max(1, Math.ceil(filteredIssues.length / PAGE_SIZE));
  const safePage = Math.min(page, pageCount);
  const visibleIssues = filteredIssues.slice(
    (safePage - 1) * PAGE_SIZE,
    safePage * PAGE_SIZE,
  );

  return (
    <section className="panel issues-panel" aria-labelledby="issues-title">
      <div className="panel__header issue-header">
        <div>
          <p className="eyebrow">{t("findings.eyebrow")}</p>
          <h2 id="issues-title">{t("findings.title")}</h2>
          <p>{t("findings.text")}</p>
        </div>
        <span className="count-badge">
          {issuesTruncated
            ? language.plural("findings.count.shown", issues.length)
            : language.plural("findings.count.total", issueCount)}
        </span>
      </div>

      {issuesTruncated && (
        <div className="issue-limit-note" role="status">
          <Icon name="info" />
          <span>{language.plural("findings.bounded", issueCount)}</span>
        </div>
      )}

      <div className="issue-toolbar">
        <label className="search-field">
          <span className="sr-only">{t("findings.search.label")}</span>
          <Icon name="search" />
          <input
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
            placeholder={t("findings.search.placeholder")}
            type="search"
            value={search}
          />
        </label>
        <label className="select-field">
          <span className="sr-only">{t("findings.filter.label")}</span>
          <select
            onChange={(event) => {
              setSeverity(event.target.value as SeverityFilter);
              setPage(1);
            }}
            value={severity}
          >
            <option value="all">{t("findings.filter.all")}</option>
            <option value="error">{t("findings.filter.error")}</option>
            <option value="warning">{t("findings.filter.warning")}</option>
            <option value="info">{t("findings.filter.info")}</option>
          </select>
        </label>
      </div>

      {visibleIssues.length > 0 ? (
        <>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>{t("findings.column.severity")}</th>
                  <th>{t("findings.column.rule")}</th>
                  <th>{t("findings.column.row")}</th>
                  <th>{t("findings.column.asset")}</th>
                  <th>{t("findings.column.value")}</th>
                  <th>{t("findings.column.message")}</th>
                  <th>{t("findings.column.suggestion")}</th>
                </tr>
              </thead>
              <tbody>
                {visibleIssues.map((issue) => {
                  const type = nameable(issue);
                  return (
                  <tr key={issue.id}>
                    <td>
                      <span
                        className={`severity-badge severity-badge--${issue.severity}`}
                      >
                        <span aria-hidden="true" />
                        {severityName(issue.severity, language)}
                      </span>
                    </td>
                    <td>
                      {/* A rule and a field are identifiers: the same in every language. */}
                      <code dir="ltr">{issue.rule}</code>
                      {issue.field && (
                        <small className="table-subtext">
                          <bdi dir="ltr">{issue.field}</bdi>
                        </small>
                      )}
                    </td>
                    <td>{issue.row ?? "—"}</td>
                    <td>
                      {issue.asset_tag ? (
                        <strong className="asset-tag" dir="auto">
                          {issue.asset_tag}
                        </strong>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="value-cell">
                      <IssueValue issue={issue} />
                    </td>
                    {/* The backend writes the message in full, in English. */}
                    <td className="message-cell">
                      <span dir="auto" lang="en">
                        {issue.message}
                      </span>
                    </td>
                    {/* A suggestion is a sentence, a field or a value of the register. */}
                    <td className="suggestion-cell">
                      {issue.suggestion === null ? (
                        "—"
                      ) : (
                        <span dir="auto">{issue.suggestion}</span>
                      )}
                      {type !== null && (
                        <NamePanelType
                          onName={() => onNamePanelType?.(type)}
                          type={type}
                        />
                      )}
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="table-footer">
            <span>
              {t("findings.range", {
                first: language.number((safePage - 1) * PAGE_SIZE + 1),
                last: language.number(
                  Math.min(safePage * PAGE_SIZE, filteredIssues.length),
                ),
                total: language.number(filteredIssues.length),
              })}
            </span>
            {pageCount > 1 && (
              <div
                className="pagination"
                aria-label={t("findings.pagination.label")}
              >
                <button
                  aria-label={t("findings.pagination.previous")}
                  className="icon-button"
                  disabled={safePage === 1}
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                  type="button"
                >
                  <Icon name="chevron-left" />
                </button>
                <span>
                  {t("findings.pagination.page", {
                    page: language.number(safePage),
                    pages: language.number(pageCount),
                  })}
                </span>
                <button
                  aria-label={t("findings.pagination.next")}
                  className="icon-button"
                  disabled={safePage === pageCount}
                  onClick={() =>
                    setPage((current) => Math.min(pageCount, current + 1))
                  }
                  type="button"
                >
                  <Icon name="chevron-right" />
                </button>
              </div>
            )}
          </div>
        </>
      ) : (
        <div className="table-empty">
          <span>
            <Icon name={issues.length === 0 ? "check" : "search"} />
          </span>
          <strong>
            {issues.length === 0
              ? t("findings.empty.title")
              : t("findings.unmatched.title")}
          </strong>
          <p>
            {issues.length === 0
              ? t("findings.empty.text")
              : t("findings.unmatched.text")}
          </p>
        </div>
      )}
    </section>
  );
}
