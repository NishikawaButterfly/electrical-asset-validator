import type { Ref } from "react";
import { useLanguage } from "../i18n/language";
import { ErrorText } from "../i18n/Sentences";

interface PanelTypesFieldProps {
  value: string;
  /** What the API refused about the panel types, as it was thrown, or null. */
  refusal: { error: unknown } | null;
  disabled?: boolean;
  inputRef?: Ref<HTMLTextAreaElement>;
  onChange: (value: string) => void;
}

export function PanelTypesField({
  value,
  refusal,
  disabled = false,
  inputRef,
  onChange,
}: PanelTypesFieldProps) {
  const { t } = useLanguage();

  return (
    <div className="mapping-panel">
      <div className="saved-mapping panel-types">
        <label htmlFor="panel-types">{t("panelTypes.label")}</label>
        <textarea
          aria-describedby={
            refusal ? "panel-types-hint panel-types-error" : "panel-types-hint"
          }
          aria-invalid={refusal ? true : undefined}
          autoComplete="off"
          disabled={disabled}
          id="panel-types"
          onChange={(event) => onChange(event.target.value)}
          ref={inputRef}
          rows={3}
          value={value}
        />
      </div>
      <p className="saved-mapping__note" id="panel-types-hint">
        {t("panelTypes.hint")}
      </p>
      {refusal && (
        <p className="saved-mapping__status panel-types__error" id="panel-types-error" role="alert">
          <ErrorText error={refusal.error} />
        </p>
      )}
    </div>
  );
}
