import type { Ref } from "react";

interface PanelTypesFieldProps {
  value: string;
  error: string | null;
  disabled?: boolean;
  inputRef?: Ref<HTMLTextAreaElement>;
  onChange: (value: string) => void;
}

export function PanelTypesField({
  value,
  error,
  disabled = false,
  inputRef,
  onChange,
}: PanelTypesFieldProps) {
  return (
    <div className="mapping-panel">
      <div className="saved-mapping panel-types">
        <label htmlFor="panel-types">Panel types of this register</label>
        <textarea
          aria-describedby={
            error ? "panel-types-hint panel-types-error" : "panel-types-hint"
          }
          aria-invalid={error ? true : undefined}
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
        The asset types that are panels in this register, one on each line,
        for example MCC. A type that contains panel, switchboard, distribution
        board or distribution_board is a panel already.
      </p>
      {error && (
        <p className="saved-mapping__status panel-types__error" id="panel-types-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
