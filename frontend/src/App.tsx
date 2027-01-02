import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";
import { api, getStoredApiToken, setStoredApiToken } from "./api/client";
import { ColumnMappingPanel } from "./components/ColumnMappingPanel";
import { ComparisonResults } from "./components/ComparisonResults";
import { FileDropzone } from "./components/FileDropzone";
import { Icon } from "./components/Icons";
import { PanelTypesField } from "./components/PanelTypesField";
import { RecentRuns } from "./components/RecentRuns";
import {
  ValidationResults,
  type RunBefore,
} from "./components/ValidationResults";
import { LanguageSelect } from "./i18n/LanguageSelect";
import { Sentences } from "./i18n/Sentences";
import { useLanguage, type Said } from "./i18n/language";
import type {
  ComparisonHistoryItem,
  ComparisonResult,
  InspectionResult,
  ReportFormat,
  RunKind,
  RunSummary,
  ValidationResult,
  ValidationSummary,
} from "./types/api";
import { decisionKey } from "./utils/decision";
import { formatQualityScore } from "./utils/format";
import {
  mappingFor,
  needsMapping,
  selectionsFor,
  type MappingSelections,
} from "./utils/mapping";
import {
  joinPanelTypes,
  parsePanelTypes,
  refusedPanelTypes,
} from "./utils/panelTypes";

type WorkspaceMode = "validate" | "compare";
type SubmissionState = "idle" | "validating" | "comparing";
type Revision = "before" | "after";
type AbortRef = RefObject<AbortController | null>;

// The API returns at most this many of each kind when it is not told how many.
const RECENT_RUNS = 50;

function newestFirst(
  validations: ValidationSummary[],
  comparisons: ComparisonHistoryItem[],
): RunSummary[] {
  return [
    ...validations.map((run) => ({ ...run, kind: "validation" as const })),
    ...comparisons.map((run) => ({ ...run, kind: "comparison" as const })),
  ]
    .sort((one, other) => Date.parse(other.created_at) - Date.parse(one.created_at))
    .slice(0, RECENT_RUNS);
}

function validationSummary(result: ValidationResult): RunSummary {
  return {
    kind: "validation",
    id: result.id,
    filename: result.filename,
    created_at: result.created_at,
    software_version: result.software_version,
    quality_score: result.quality_score,
    can_be_accepted: result.can_be_accepted,
    panel_types: result.panel_types,
    metrics: result.metrics,
  };
}

function comparisonSummary(result: ComparisonResult): RunSummary {
  return {
    kind: "comparison",
    id: result.id,
    before_filename: result.before_filename,
    after_filename: result.after_filename,
    created_at: result.created_at,
    software_version: result.software_version,
    summary: result.summary,
  };
}

function getDownloadName(
  kind: RunKind,
  filename: string,
  format: ReportFormat,
): string {
  const baseName = filename.replace(/\.(csv|xlsx)$/i, "") || kind;
  return `${baseName}-${kind}-report.${format}`;
}

function describeSavedMappings(shared: boolean, minutes: number): Said[] {
  const owner: Said = { key: shared ? "saved.note.token" : "saved.note.session" };
  if (minutes <= 0) return [owner];
  return [owner, { count: "saved.note.retention", n: minutes }];
}

export default function App() {
  const language = useLanguage();
  const { t } = language;
  const [mode, setMode] = useState<WorkspaceMode>("validate");
  const [validationFile, setValidationFile] = useState<File | null>(null);
  const [beforeFile, setBeforeFile] = useState<File | null>(null);
  const [afterFile, setAfterFile] = useState<File | null>(null);
  const [submissionState, setSubmissionState] =
    useState<SubmissionState>("idle");
  // What went wrong is kept as a key or as the error itself, and written in the language in use.
  const [submissionError, setSubmissionError] = useState<Said | null>(null);
  const [validationResult, setValidationResult] =
    useState<ValidationResult | null>(null);
  const [comparisonResult, setComparisonResult] =
    useState<ComparisonResult | null>(null);
  const [recentItems, setRecentItems] = useState<RunSummary[]>([]);
  const [recentLoading, setRecentLoading] = useState(true);
  const [recentError, setRecentError] = useState<Said | null>(null);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<ReportFormat | null>(null);
  const [downloadError, setDownloadError] = useState<Said | null>(null);
  // Whether the result on the page was just made or was opened from the history.
  const [announced, setAnnounced] = useState<"made" | "opened" | null>(null);
  const [inspection, setInspection] = useState<InspectionResult | null>(null);
  const [mappingSelections, setMappingSelections] =
    useState<MappingSelections>({});
  const [revisionInspections, setRevisionInspections] = useState<
    Record<Revision, InspectionResult | null>
  >({ before: null, after: null });
  const [revisionSelections, setRevisionSelections] =
    useState<MappingSelections>({});
  const [configLoaded, setConfigLoaded] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [retentionMinutes, setRetentionMinutes] = useState(0);
  const [apiToken, setApiToken] = useState(() => getStoredApiToken());
  const [tokenDraft, setTokenDraft] = useState(() => getStoredApiToken());
  const [panelTypesText, setPanelTypesText] = useState("");
  // Each refusal is another object, so that the same sentence twice is two refusals.
  const [panelTypesRefusal, setPanelTypesRefusal] = useState<{
    error: unknown;
  } | null>(null);
  // Whether the result on the page is of the file that is selected.
  const [resultOfFile, setResultOfFile] = useState(false);
  const [runBefore, setRunBefore] = useState<RunBefore | null>(null);
  const panelTypesRef = useRef<HTMLTextAreaElement>(null);
  const resultsRef = useRef<HTMLElement>(null);
  const inspectionAbortRef = useRef<AbortController | null>(null);
  const beforeAbortRef = useRef<AbortController | null>(null);
  const afterAbortRef = useRef<AbortController | null>(null);

  const isSubmitting = submissionState !== "idle";

  const clearResults = () => {
    setValidationResult(null);
    setComparisonResult(null);
    setAnnounced(null);
    setDownloadError(null);
  };

  const revealResults = (how: "made" | "opened") => {
    setAnnounced(how);
    window.requestAnimationFrame(() => {
      resultsRef.current?.focus();
      resultsRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    });
  };

  useEffect(() => {
    const controller = new AbortController();

    api
      .getConfig(controller.signal)
      .then((config) => {
        setAuthRequired(Boolean(config.auth_required));
        setRetentionMinutes(config.retention_minutes ?? 0);
      })
      .catch(() => {
        // Backends without /config are open deployments.
        setAuthRequired(false);
      })
      .finally(() => setConfigLoaded(true));

    return () => controller.abort();
  }, []);

  // Without a token every request would answer 401, so the history fetch
  // waits until one is supplied; the render derives an empty, non-loading
  // list for that state instead of storing it.
  const recentBlocked = authRequired && !apiToken;

  useEffect(() => {
    if (!configLoaded || recentBlocked) return;

    const controller = new AbortController();

    Promise.all([
      api.listValidations(controller.signal),
      api.listComparisons(controller.signal),
    ])
      .then(([validations, comparisons]) => {
        setRecentItems(newestFirst(validations, comparisons));
        setRecentError(null);
      })
      .catch((error: unknown) => {
        if ((error as { name?: string }).name !== "AbortError") {
          setRecentError({ error });
        }
      })
      .finally(() => setRecentLoading(false));

    return () => controller.abort();
  }, [configLoaded, recentBlocked, apiToken]);

  // A refusal is read where it can be corrected.
  useEffect(() => {
    if (panelTypesRefusal) panelTypesRef.current?.focus();
  }, [panelTypesRefusal]);

  const refusePanelTypes = (error: unknown) => setPanelTypesRefusal({ error });

  const refuseFile = () => setSubmissionError({ key: "file.refused" });

  const handlePanelTypesChange = (text: string) => {
    setPanelTypesText(text);
    setPanelTypesRefusal(null);
  };

  const handleTokenSubmit = (event: FormEvent) => {
    event.preventDefault();
    const token = tokenDraft.trim();
    setStoredApiToken(token);
    setApiToken(token);
    setSubmissionError(null);
  };

  const selectMode = (nextMode: WorkspaceMode) => {
    if (isSubmitting) return;
    setMode(nextMode);
    setSubmissionError(null);
    if (nextMode !== mode) clearResults();
  };

  const inspectFile = (
    file: File | null,
    abortRef: AbortRef,
    onInspected: (result: InspectionResult) => void,
  ) => {
    abortRef.current?.abort();
    if (!file) return;

    const controller = new AbortController();
    abortRef.current = controller;

    api
      .createInspection(file, controller.signal)
      .then((result) => {
        // The answer about a file that was replaced comes too late.
        if (!controller.signal.aborted) onInspected(result);
      })
      .catch(() => {
        // A failed inspection never blocks a run; the backend reports
        // contract problems when the file is submitted.
      });
  };

  const handleValidationFileChange = (file: File | null) => {
    setValidationFile(file);
    setSubmissionError(null);
    clearResults();
    setInspection(null);
    setMappingSelections({});
    handlePanelTypesChange("");
    inspectFile(file, inspectionAbortRef, setInspection);
  };

  const handleRevisionFileChange = (revision: Revision, file: File | null) => {
    const isBefore = revision === "before";
    const remaining = revisionInspections[isBefore ? "after" : "before"];

    (isBefore ? setBeforeFile : setAfterFile)(file);
    setSubmissionError(null);
    clearResults();
    setRevisionInspections((current) => ({ ...current, [revision]: null }));
    // What the other file does not use goes with the file that leaves.
    setRevisionSelections((current) => selectionsFor(remaining, current));
    inspectFile(file, isBefore ? beforeAbortRef : afterAbortRef, (result) =>
      setRevisionInspections((current) => ({ ...current, [revision]: result })),
    );
  };

  const addRecent = (run: RunSummary) =>
    setRecentItems((items) => [
      run,
      ...items.filter((item) => item.id !== run.id),
    ]);

  const runValidation = async (
    panelTypes: string[],
    before: RunBefore | null,
  ) => {
    if (!validationFile || isSubmitting) return;

    setSubmissionState("validating");
    setSubmissionError(null);
    setPanelTypesRefusal(null);
    clearResults();

    try {
      const result = await api.createValidation(
        validationFile,
        mappingFor(inspection, mappingSelections),
        panelTypes,
      );
      setValidationResult(result);
      setResultOfFile(true);
      setRunBefore(before);
      setComparisonResult(null);
      addRecent(validationSummary(result));
      revealResults("made");
    } catch (error) {
      if (refusedPanelTypes(error)) {
        refusePanelTypes(error);
      } else {
        setSubmissionError({ error });
      }
    } finally {
      setSubmissionState("idle");
    }
  };

  const handleValidation = (event: FormEvent) => {
    event.preventDefault();
    void runValidation(parsePanelTypes(panelTypesText), null);
  };

  // A type of a finding reaches the field here and nowhere else.
  const handleNamePanelType = (type: string) => {
    if (!validationResult || isSubmitting) return;
    const panelTypes = [...parsePanelTypes(panelTypesText), type];
    setPanelTypesText(joinPanelTypes(panelTypes));
    void runValidation(panelTypes, {
      type,
      qualityScore: validationResult.quality_score,
      issueCount: validationResult.metrics.issue_count,
    });
  };

  const handleComparison = async (event: FormEvent) => {
    event.preventDefault();
    if (!beforeFile || !afterFile || isSubmitting) return;

    setSubmissionState("comparing");
    setSubmissionError(null);
    clearResults();

    try {
      const result = await api.createComparison(
        beforeFile,
        afterFile,
        mappingFor(revisionInspections.before, revisionSelections),
        mappingFor(revisionInspections.after, revisionSelections),
      );
      setComparisonResult(result);
      addRecent(comparisonSummary(result));
      revealResults("made");
    } catch (error) {
      setSubmissionError({ error });
    } finally {
      setSubmissionState("idle");
    }
  };

  const handleOpenRun = async (run: RunSummary) => {
    if (openingId) return;

    setOpeningId(run.id);
    setSubmissionError(null);
    clearResults();

    try {
      if (run.kind === "comparison") {
        const result = await api.getComparison(run.id);
        setMode("compare");
        setComparisonResult(result);
        revealResults("opened");
      } else {
        const result = await api.getValidation(run.id);
        setMode("validate");
        setValidationResult(result);
        setResultOfFile(false);
        setRunBefore(null);
        revealResults("opened");
      }
    } catch (error) {
      setSubmissionError({ error });
    } finally {
      setOpeningId(null);
    }
  };

  const handleDownload = async (
    kind: RunKind,
    id: string,
    filename: string,
    format: ReportFormat,
  ) => {
    if (downloading) return;

    setDownloading(format);
    setDownloadError(null);

    try {
      const report = await api.downloadReport(kind, id, format);
      const objectUrl = URL.createObjectURL(report);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = getDownloadName(kind, filename, format);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
    } catch (error) {
      setDownloadError({ error });
    } finally {
      setDownloading(null);
    }
  };

  const savedNote = describeSavedMappings(authRequired, retentionMinutes);
  // The sentence of the operator, shown as it was written in every language.
  const demoNotice = String(import.meta.env.VITE_DEMO_NOTICE ?? "").trim();
  // The notice of the public demo is the page's own, so it has a language. The minutes are
  // the ones that the API reports, and it waits for them.
  const publicDemo = String(import.meta.env.VITE_PUBLIC_DEMO ?? "").trim() === "true";

  // What a screen reader hears when a result arrives, in the language in use.
  const announce = (): string => {
    if (announced === null) return "";
    if (validationResult) {
      return language.plural(
        announced === "made" ? "announce.validated" : "announce.opened.validation",
        validationResult.metrics.issue_count,
        {
          file: validationResult.filename,
          decision: t(decisionKey(validationResult)),
          score: formatQualityScore(validationResult.quality_score, language),
        },
      );
    }
    if (comparisonResult) {
      const counts = {
        added: language.number(comparisonResult.summary.added),
        removed: language.number(comparisonResult.summary.removed),
        changed: language.number(comparisonResult.summary.changed),
      };
      return announced === "made"
        ? t("announce.compared", counts)
        : t("announce.opened.comparison", {
            before: comparisonResult.before_filename,
            after: comparisonResult.after_filename,
            ...counts,
          });
    }
    return "";
  };

  return (
    <div className="app-shell">
      {demoNotice ? (
        <p className="demo-notice" dir="auto" role="note">
          {demoNotice}
        </p>
      ) : publicDemo && configLoaded ? (
        <p className="demo-notice" role="note">
          {retentionMinutes > 0
            ? language.plural("demo.notice.minutes", retentionMinutes)
            : t("demo.notice")}
        </p>
      ) : null}
      <header className="topbar">
        <a className="brand" href="#main">
          <span className="brand__mark">
            <Icon name="spark" />
          </span>
          <span>
            <strong>{t("brand.name")}</strong>
            <small>{t("brand.tagline")}</small>
          </span>
        </a>
        <div className="topbar__end">
          <div className="topbar__context">
            <span className="status-dot" />
            {t("header.context")}
          </div>
          <LanguageSelect />
        </div>
      </header>

      <main id="main">
        <section className="hero">
          <div className="hero__content">
            <p className="eyebrow eyebrow--light">{t("hero.eyebrow")}</p>
            <h1>{t("hero.title")}</h1>
            <p className="hero__lede">{t("hero.lede")}</p>
          </div>
          <div className="hero__checks" aria-label={t("hero.checks.label")}>
            <div>
              <Icon name="shield" />
              <span>
                <strong>{t("hero.checks.rules.title")}</strong>
                <small>{t("hero.checks.rules.text")}</small>
              </span>
            </div>
            <div>
              <Icon name="compare" />
              <span>
                <strong>{t("hero.checks.revisions.title")}</strong>
                <small>{t("hero.checks.revisions.text")}</small>
              </span>
            </div>
          </div>
        </section>

        <div className="content-shell">
          {authRequired && (
            <section aria-labelledby="token-title" className="panel token-panel">
              <div>
                <strong id="token-title">{t("token.title")}</strong>
                <p>{t("token.text")}</p>
              </div>
              <form onSubmit={handleTokenSubmit}>
                <label className="sr-only" htmlFor="api-token">
                  {t("token.label")}
                </label>
                <input
                  autoComplete="off"
                  id="api-token"
                  onChange={(event) => setTokenDraft(event.target.value)}
                  placeholder={t("token.placeholder")}
                  type="password"
                  value={tokenDraft}
                />
                <button className="button button--primary" type="submit">
                  {apiToken ? t("token.update") : t("token.use")}
                </button>
              </form>
            </section>
          )}
          <section className="workspace panel" aria-labelledby="workspace-title">
            <div className="workspace__intro">
              <div>
                <p className="eyebrow">{t("workspace.eyebrow")}</p>
                <h2 id="workspace-title">{t("workspace.title")}</h2>
                <p>{t("workspace.text")}</p>
              </div>
              <span className="secure-note">
                <Icon name="shield" />
                {t("workspace.note")}
              </span>
            </div>

            <div
              className="mode-tabs"
              role="tablist"
              aria-label={t("workspace.mode.label")}
            >
              <button
                aria-controls="validate-panel"
                aria-selected={mode === "validate"}
                className={mode === "validate" ? "mode-tab mode-tab--active" : "mode-tab"}
                disabled={isSubmitting}
                id="validate-tab"
                onClick={() => selectMode("validate")}
                role="tab"
                type="button"
              >
                <span>
                  <Icon name="shield" />
                </span>
                <span>
                  <strong>{t("workspace.mode.validate.title")}</strong>
                  <small>{t("workspace.mode.validate.text")}</small>
                </span>
              </button>
              <button
                aria-controls="compare-panel"
                aria-selected={mode === "compare"}
                className={mode === "compare" ? "mode-tab mode-tab--active" : "mode-tab"}
                disabled={isSubmitting}
                id="compare-tab"
                onClick={() => selectMode("compare")}
                role="tab"
                type="button"
              >
                <span>
                  <Icon name="compare" />
                </span>
                <span>
                  <strong>{t("workspace.mode.compare.title")}</strong>
                  <small>{t("workspace.mode.compare.text")}</small>
                </span>
              </button>
            </div>

            {mode === "validate" ? (
              <form
                aria-labelledby="validate-tab"
                className="analysis-form"
                id="validate-panel"
                onSubmit={handleValidation}
                role="tabpanel"
              >
                <FileDropzone
                  description={t("validate.file.description")}
                  disabled={isSubmitting}
                  file={validationFile}
                  id="validation-file"
                  label={t("validate.file.label")}
                  onFileChange={handleValidationFileChange}
                  onInvalidFile={refuseFile}
                />
                {needsMapping(inspection) && (
                  <ColumnMappingPanel
                    key={apiToken}
                    disabled={isSubmitting}
                    files={[{ name: "file", inspection }]}
                    onSelect={(key, field) =>
                      setMappingSelections((selections) => ({
                        ...selections,
                        [key]: field,
                      }))
                    }
                    onApply={setMappingSelections}
                    onApplyPanelTypes={(types) =>
                      handlePanelTypesChange(joinPanelTypes(types))
                    }
                    onPanelTypesRefused={refusePanelTypes}
                    panelTypes={parsePanelTypes(panelTypesText)}
                    savedNote={savedNote}
                    selections={mappingSelections}
                  />
                )}
                {validationFile && (
                  <PanelTypesField
                    disabled={isSubmitting}
                    refusal={panelTypesRefusal}
                    inputRef={panelTypesRef}
                    onChange={handlePanelTypesChange}
                    value={panelTypesText}
                  />
                )}
                <div className="form-action">
                  <span>
                    {validationFile ? t("validate.ready") : t("validate.waiting")}
                  </span>
                  <button
                    className="button button--primary"
                    disabled={!validationFile || isSubmitting}
                    type="submit"
                  >
                    {submissionState === "validating" ? (
                      <>
                        <span className="button-spinner" />
                        {t("validate.running")}
                      </>
                    ) : (
                      <>
                        {t("validate.run")}
                        <Icon name="arrow-right" />
                      </>
                    )}
                  </button>
                </div>
              </form>
            ) : (
              <form
                aria-labelledby="compare-tab"
                className="analysis-form"
                id="compare-panel"
                onSubmit={handleComparison}
                role="tabpanel"
              >
                <div className="comparison-files">
                  <FileDropzone
                    description={t("compare.before.description")}
                    disabled={isSubmitting}
                    file={beforeFile}
                    id="before-file"
                    label={t("compare.before.label")}
                    onFileChange={(file) =>
                      handleRevisionFileChange("before", file)
                    }
                    onInvalidFile={refuseFile}
                  />
                  <div className="comparison-arrow" aria-hidden="true">
                    <Icon name="arrow-right" />
                  </div>
                  <FileDropzone
                    description={t("compare.after.description")}
                    disabled={isSubmitting}
                    file={afterFile}
                    id="after-file"
                    label={t("compare.after.label")}
                    onFileChange={(file) =>
                      handleRevisionFileChange("after", file)
                    }
                    onInvalidFile={refuseFile}
                  />
                </div>
                {(needsMapping(revisionInspections.before) ||
                  needsMapping(revisionInspections.after)) && (
                  <ColumnMappingPanel
                    key={apiToken}
                    disabled={isSubmitting}
                    files={[
                      {
                        name: "before file",
                        inspection: revisionInspections.before,
                      },
                      {
                        name: "after file",
                        inspection: revisionInspections.after,
                      },
                    ]}
                    onSelect={(key, field) =>
                      setRevisionSelections((selections) => ({
                        ...selections,
                        [key]: field,
                      }))
                    }
                    onApply={setRevisionSelections}
                    savedNote={savedNote}
                    selections={revisionSelections}
                  />
                )}
                <div className="form-action">
                  <span>
                    {beforeFile && afterFile
                      ? t("compare.ready")
                      : t("compare.waiting")}
                  </span>
                  <button
                    className="button button--primary"
                    disabled={!beforeFile || !afterFile || isSubmitting}
                    type="submit"
                  >
                    {submissionState === "comparing" ? (
                      <>
                        <span className="button-spinner" />
                        {t("compare.running")}
                      </>
                    ) : (
                      <>
                        {t("compare.run")}
                        <Icon name="arrow-right" />
                      </>
                    )}
                  </button>
                </div>
              </form>
            )}

            <div aria-live="polite">
              {isSubmitting && (
                <div className="progress-banner" role="status">
                  <span className="progress-banner__icon">
                    <span className="progress-spinner" />
                  </span>
                  <span>
                    <strong>
                      {submissionState === "validating"
                        ? t("progress.validating.title")
                        : t("progress.comparing.title")}
                    </strong>
                    <small>
                      {submissionState === "validating"
                        ? t("progress.validating.text")
                        : t("progress.comparing.text")}
                    </small>
                  </span>
                  <span className="progress-track">
                    <span />
                  </span>
                </div>
              )}
            </div>

            {submissionError && (
              <div className="inline-alert inline-alert--error" role="alert">
                <Icon name="warning" />
                <span>
                  <strong>{t("error.title")}</strong>
                  <small>
                    <Sentences said={[submissionError]} />
                  </small>
                </span>
                <button
                  aria-label={t("error.dismiss")}
                  className="icon-button"
                  onClick={() => setSubmissionError(null)}
                  type="button"
                >
                  <Icon name="x" />
                </button>
              </div>
            )}
          </section>

          <aside className="workflow-note">
            <p className="eyebrow">{t("steps.eyebrow")}</p>
            <h2>{t("steps.title")}</h2>
            <ol>
              <li>
                <span>01</span>
                <div>
                  <strong>{t("steps.upload.title")}</strong>
                  <p>{t("steps.upload.text")}</p>
                </div>
              </li>
              <li>
                <span>02</span>
                <div>
                  <strong>{t("steps.inspect.title")}</strong>
                  <p>{t("steps.inspect.text")}</p>
                </div>
              </li>
              <li>
                <span>03</span>
                <div>
                  <strong>{t("steps.report.title")}</strong>
                  <p>{t("steps.report.text")}</p>
                </div>
              </li>
            </ol>
          </aside>

          {(validationResult || comparisonResult) && (
            <section
              ref={resultsRef}
              aria-label={t("results.label")}
              className="results-region"
              id="results"
              tabIndex={-1}
            >
              {validationResult && (
                <ValidationResults
                  before={runBefore}
                  downloadError={downloadError}
                  namedPanelTypes={parsePanelTypes(panelTypesText)}
                  onNamePanelType={
                    resultOfFile && validationFile
                      ? handleNamePanelType
                      : undefined
                  }
                  downloading={downloading}
                  onDownload={(format) =>
                    void handleDownload(
                      "validation",
                      validationResult.id,
                      validationResult.filename,
                      format,
                    )
                  }
                  result={validationResult}
                />
              )}
              {comparisonResult && (
                <ComparisonResults
                  downloadError={downloadError}
                  downloading={downloading}
                  key={comparisonResult.id}
                  onDownload={(format) =>
                    void handleDownload(
                      "comparison",
                      comparisonResult.id,
                      comparisonResult.after_filename,
                      format,
                    )
                  }
                  result={comparisonResult}
                />
              )}
            </section>
          )}

          <p aria-live="polite" className="sr-only">
            {announce()}
          </p>

          <RecentRuns
            error={recentBlocked ? null : recentError}
            items={recentBlocked ? [] : recentItems}
            loading={recentLoading && !recentBlocked}
            onOpen={handleOpenRun}
            openingId={openingId}
          />
        </div>
      </main>

      <footer>
        <span>{t("footer.name")}</span>
        <span>{t("footer.text")}</span>
      </footer>
    </div>
  );
}
