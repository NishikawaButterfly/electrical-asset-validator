import { useLanguage, type Said } from "../i18n/language";
import { Sentences } from "../i18n/Sentences";
import type { ReportFormat } from "../types/api";
import { Icon } from "./Icons";

export interface ReportDownload {
  downloading: ReportFormat | null;
  downloadError: Said | null;
  onDownload: (format: ReportFormat) => void;
}

export function ReportActions({
  downloading,
  onDownload,
}: Omit<ReportDownload, "downloadError">) {
  const { t } = useLanguage();

  return (
    <div className="report-actions">
      <button
        className="button button--secondary"
        disabled={downloading !== null}
        onClick={() => onDownload("xlsx")}
        type="button"
      >
        <Icon name="download" />
        {downloading === "xlsx" ? t("report.preparing") : t("report.excel")}
      </button>
      <button
        className="button button--dark"
        disabled={downloading !== null}
        onClick={() => onDownload("pdf")}
        type="button"
      >
        <Icon name="download" />
        {downloading === "pdf" ? t("report.preparing") : t("report.pdf")}
      </button>
    </div>
  );
}

export function DownloadError({ message }: { message: Said | null }) {
  if (!message) return null;

  return (
    <div className="inline-alert inline-alert--error" role="alert">
      <Icon name="warning" />
      <span>
        {/* One element in the column of the alert: its children are drawn below each other. */}
        <span>
          <Sentences said={[message]} />
        </span>
      </span>
    </div>
  );
}
