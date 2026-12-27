import type { ReportFormat } from "../types/api";
import { Icon } from "./Icons";

export interface ReportDownload {
  downloading: ReportFormat | null;
  downloadError: string | null;
  onDownload: (format: ReportFormat) => void;
}

export function ReportActions({
  downloading,
  onDownload,
}: Omit<ReportDownload, "downloadError">) {
  return (
    <div className="report-actions">
      <button
        className="button button--secondary"
        disabled={downloading !== null}
        onClick={() => onDownload("xlsx")}
        type="button"
      >
        <Icon name="download" />
        {downloading === "xlsx" ? "Preparing…" : "Download Excel"}
      </button>
      <button
        className="button button--dark"
        disabled={downloading !== null}
        onClick={() => onDownload("pdf")}
        type="button"
      >
        <Icon name="download" />
        {downloading === "pdf" ? "Preparing…" : "Download PDF"}
      </button>
    </div>
  );
}

export function DownloadError({ message }: { message: string | null }) {
  if (!message) return null;

  return (
    <div className="inline-alert inline-alert--error" role="alert">
      <Icon name="warning" />
      <span>{message}</span>
    </div>
  );
}
