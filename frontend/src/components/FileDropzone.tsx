import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { useLanguage } from "../i18n/language";
import { isAcceptedAssetFile } from "../utils/files";
import { formatBytes } from "../utils/format";
import { Icon } from "./Icons";

const ACCEPT_ATTRIBUTE =
  ".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

interface FileDropzoneProps {
  id: string;
  label: string;
  description: string;
  file: File | null;
  disabled?: boolean;
  onFileChange: (file: File | null) => void;
  /** Called for a file that is neither CSV nor XLSX. The form says so. */
  onInvalidFile: () => void;
}

export function FileDropzone({
  id,
  label,
  description,
  file,
  disabled = false,
  onFileChange,
  onInvalidFile,
}: FileDropzoneProps) {
  const language = useLanguage();
  const { t } = language;
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);

  const selectFile = (candidate?: File) => {
    if (!candidate) return;

    if (!isAcceptedAssetFile(candidate)) {
      onInvalidFile();
      return;
    }

    onFileChange(candidate);
  };

  const handleInput = (event: ChangeEvent<HTMLInputElement>) => {
    selectFile(event.target.files?.[0]);
    event.target.value = "";
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (!disabled) selectFile(event.dataTransfer.files[0]);
  };

  return (
    <div className="file-field">
      <div className="file-field__heading">
        <label htmlFor={id}>{label}</label>
        <span>{t("file.formats")}</span>
      </div>
      <p className="file-field__description" id={`${id}-description`}>
        {description}
      </p>

      {file ? (
        <div className="selected-file">
          <span className="selected-file__icon">
            <Icon name="file" />
          </span>
          <span className="selected-file__details">
            <strong title={file.name}>
              <bdi>{file.name}</bdi>
            </strong>
            <small>
              <bdi>{formatBytes(file.size, language)}</bdi>
            </small>
          </span>
          <button
            aria-label={t("file.remove", { name: file.name })}
            className="icon-button"
            disabled={disabled}
            onClick={() => onFileChange(null)}
            type="button"
          >
            <Icon name="x" />
          </button>
        </div>
      ) : (
        <div
          className={`dropzone${isDragging ? " dropzone--active" : ""}`}
          onDragEnter={(event) => {
            event.preventDefault();
            if (!disabled) setIsDragging(true);
          }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node)) {
              setIsDragging(false);
            }
          }}
          onDragOver={(event) => event.preventDefault()}
          onDrop={handleDrop}
        >
          <span className="dropzone__icon">
            <Icon name="upload" />
          </span>
          <div>
            <strong>{t("file.drop.title")}</strong>
            <p>{t("file.drop.text")}</p>
          </div>
          <button
            className="button button--secondary button--small"
            disabled={disabled}
            onClick={() => inputRef.current?.click()}
            type="button"
          >
            {t("file.choose")}
          </button>
        </div>
      )}

      <input
        ref={inputRef}
        accept={ACCEPT_ATTRIBUTE}
        aria-describedby={`${id}-description`}
        className="sr-only"
        disabled={disabled}
        id={id}
        onChange={handleInput}
        type="file"
      />
    </div>
  );
}
