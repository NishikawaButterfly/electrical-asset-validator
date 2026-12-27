import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";
import {
  api,
  getErrorMessage,
  getStoredApiToken,
  setStoredApiToken,
} from "./api/client";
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

function describeSavedMappings(shared: boolean, minutes: number): string {
  const owner = shared
    ? "Everyone with this API token shares its saved mappings."
    : "Saved mappings belong to this browser session.";
  if (minutes <= 0) return owner;
  const time = `${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
  return `${owner} This server deletes a mapping ${time} after it was last saved.`;
}

export default function App() {
  const [mode, setMode] = useState<WorkspaceMode>("validate");
  const [validationFile, setValidationFile] = useState<File | null>(null);
  const [beforeFile, setBeforeFile] = useState<File | null>(null);
  const [afterFile, setAfterFile] = useState<File | null>(null);
  const [submissionState, setSubmissionState] =
    useState<SubmissionState>("idle");
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const [validationResult, setValidationResult] =
    useState<ValidationResult | null>(null);
  const [comparisonResult, setComparisonResult] =
    useState<ComparisonResult | null>(null);
  const [recentItems, setRecentItems] = useState<RunSummary[]>([]);
  const [recentLoading, setRecentLoading] = useState(true);
  const [recentError, setRecentError] = useState<string | null>(null);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<ReportFormat | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [completionAnnouncement, setCompletionAnnouncement] = useState("");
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
    text: string;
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
    setCompletionAnnouncement("");
    setDownloadError(null);
  };

  const revealResults = (announcement: string) => {
    setCompletionAnnouncement(announcement);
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
          setRecentError(getErrorMessage(error));
        }
      })
      .finally(() => setRecentLoading(false));

    return () => controller.abort();
  }, [configLoaded, recentBlocked, apiToken]);

  // A refusal is read where it can be corrected.
  useEffect(() => {
    if (panelTypesRefusal) panelTypesRef.current?.focus();
  }, [panelTypesRefusal]);

  const refusePanelTypes = (text: string) => setPanelTypesRefusal({ text });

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
      revealResults(
        `Validation complete for ${result.filename}. Quality score ${formatQualityScore(result.quality_score)} out of 100 with ${result.metrics.issue_count} issues.`,
      );
    } catch (error) {
      if (refusedPanelTypes(error)) {
        refusePanelTypes(error.message);
      } else {
        setSubmissionError(getErrorMessage(error));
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
      revealResults(
        `Comparison complete. ${result.summary.added} added, ${result.summary.removed} removed, and ${result.summary.changed} changed assets.`,
      );
    } catch (error) {
      setSubmissionError(getErrorMessage(error));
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
        revealResults(
          `Opened comparison of ${result.before_filename} and ${result.after_filename}. ${result.summary.added} added, ${result.summary.removed} removed, and ${result.summary.changed} changed assets.`,
        );
      } else {
        const result = await api.getValidation(run.id);
        setMode("validate");
        setValidationResult(result);
        setResultOfFile(false);
        setRunBefore(null);
        revealResults(
          `Opened validation for ${result.filename}. Quality score ${formatQualityScore(result.quality_score)} out of 100 with ${result.metrics.issue_count} issues.`,
        );
      }
    } catch (error) {
      setSubmissionError(getErrorMessage(error));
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
      setDownloadError(getErrorMessage(error));
    } finally {
      setDownloading(null);
    }
  };

  const savedNote = describeSavedMappings(authRequired, retentionMinutes);
  const demoNotice = String(import.meta.env.VITE_DEMO_NOTICE ?? "").trim();

  return (
    <div className="app-shell">
      {demoNotice ? (
        <p className="demo-notice" role="note">
          {demoNotice}
        </p>
      ) : null}
      <header className="topbar">
        <a className="brand" href="#main">
          <span className="brand__mark">
            <Icon name="spark" />
          </span>
          <span>
            <strong>Electrical Asset Validator</strong>
            <small>Engineering data quality</small>
          </span>
        </a>
        <div className="topbar__context">
          <span className="status-dot" />
          Validation workspace
        </div>
      </header>

      <main id="main">
        <section className="hero">
          <div className="hero__content">
            <p className="eyebrow eyebrow--light">Asset register assurance</p>
            <h1>Trust the register before it reaches site.</h1>
            <p className="hero__lede">
              Check electrical asset data for quality issues, or compare two
              revisions to surface exactly what changed.
            </p>
          </div>
          <div className="hero__checks" aria-label="Validation capabilities">
            <div>
              <Icon name="shield" />
              <span>
                <strong>Deterministic checks</strong>
                <small>Clear, traceable rule findings</small>
              </span>
            </div>
            <div>
              <Icon name="compare" />
              <span>
                <strong>Revision control</strong>
                <small>Added, removed, and changed assets</small>
              </span>
            </div>
          </div>
        </section>

        <div className="content-shell">
          {authRequired && (
            <section aria-labelledby="token-title" className="panel token-panel">
              <div>
                <strong id="token-title">API token required</strong>
                <p>
                  This deployment only answers requests that carry an access
                  token. The token stays in this browser.
                </p>
              </div>
              <form onSubmit={handleTokenSubmit}>
                <label className="sr-only" htmlFor="api-token">
                  API token
                </label>
                <input
                  autoComplete="off"
                  id="api-token"
                  onChange={(event) => setTokenDraft(event.target.value)}
                  placeholder="Paste the token from your operator"
                  type="password"
                  value={tokenDraft}
                />
                <button className="button button--primary" type="submit">
                  {apiToken ? "Update token" : "Use token"}
                </button>
              </form>
            </section>
          )}
          <section className="workspace panel" aria-labelledby="workspace-title">
            <div className="workspace__intro">
              <div>
                <p className="eyebrow">New run</p>
                <h2 id="workspace-title">Start an analysis</h2>
                <p>
                  Upload exported engineering data in CSV or XLSX format.
                </p>
              </div>
              <span className="secure-note">
                <Icon name="shield" />
                Files are sent when you select them
              </span>
            </div>

            <div className="mode-tabs" role="tablist" aria-label="Analysis mode">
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
                  <strong>Validate file</strong>
                  <small>Run data-quality checks</small>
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
                  <strong>Compare revisions</strong>
                  <small>Find revision differences</small>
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
                  description="Select the asset register you want to check."
                  disabled={isSubmitting}
                  file={validationFile}
                  id="validation-file"
                  label="Asset register"
                  onFileChange={handleValidationFileChange}
                  onInvalidFile={setSubmissionError}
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
                    error={panelTypesRefusal?.text ?? null}
                    inputRef={panelTypesRef}
                    onChange={handlePanelTypesChange}
                    value={panelTypesText}
                  />
                )}
                <div className="form-action">
                  <span>
                    {validationFile
                      ? "Ready to validate"
                      : "Select one file to continue"}
                  </span>
                  <button
                    className="button button--primary"
                    disabled={!validationFile || isSubmitting}
                    type="submit"
                  >
                    {submissionState === "validating" ? (
                      <>
                        <span className="button-spinner" />
                        Validating…
                      </>
                    ) : (
                      <>
                        Run validation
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
                    description="The earlier asset register."
                    disabled={isSubmitting}
                    file={beforeFile}
                    id="before-file"
                    label="Before revision"
                    onFileChange={(file) =>
                      handleRevisionFileChange("before", file)
                    }
                    onInvalidFile={setSubmissionError}
                  />
                  <div className="comparison-arrow" aria-hidden="true">
                    <Icon name="arrow-right" />
                  </div>
                  <FileDropzone
                    description="The updated asset register."
                    disabled={isSubmitting}
                    file={afterFile}
                    id="after-file"
                    label="After revision"
                    onFileChange={(file) =>
                      handleRevisionFileChange("after", file)
                    }
                    onInvalidFile={setSubmissionError}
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
                      ? "Ready to compare"
                      : "Select both revisions to continue"}
                  </span>
                  <button
                    className="button button--primary"
                    disabled={!beforeFile || !afterFile || isSubmitting}
                    type="submit"
                  >
                    {submissionState === "comparing" ? (
                      <>
                        <span className="button-spinner" />
                        Comparing…
                      </>
                    ) : (
                      <>
                        Compare revisions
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
                        ? "Validating your asset register"
                        : "Comparing both revisions"}
                    </strong>
                    <small>
                      The service is processing the uploaded{" "}
                      {submissionState === "validating" ? "file" : "files"}.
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
                  <strong>Analysis could not be completed</strong>
                  <small>{submissionError}</small>
                </span>
                <button
                  aria-label="Dismiss error"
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
            <p className="eyebrow">What you receive</p>
            <h2>From raw register to clear action.</h2>
            <ol>
              <li>
                <span>01</span>
                <div>
                  <strong>Upload</strong>
                  <p>Provide an exported CSV or XLSX asset register.</p>
                </div>
              </li>
              <li>
                <span>02</span>
                <div>
                  <strong>Inspect</strong>
                  <p>Review rule, row, asset, and correction guidance.</p>
                </div>
              </li>
              <li>
                <span>03</span>
                <div>
                  <strong>Report</strong>
                  <p>Download the generated Excel or PDF report.</p>
                </div>
              </li>
            </ol>
          </aside>

          {(validationResult || comparisonResult) && (
            <section
              ref={resultsRef}
              aria-label="Analysis results"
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
            {completionAnnouncement}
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
        <span>Electrical Asset Validator</span>
        <span>Built for traceable engineering data quality.</span>
      </footer>
    </div>
  );
}
