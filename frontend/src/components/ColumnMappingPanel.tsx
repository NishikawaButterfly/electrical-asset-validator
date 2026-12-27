import {
  headerKey,
  mappingFor,
  needsMapping,
  type MappingFile,
  type MappingSelections,
} from "../utils/mapping";
import { SavedMappings } from "./SavedMappings";

interface ColumnMappingPanelProps {
  files: MappingFile[];
  selections: MappingSelections;
  disabled?: boolean;
  savedNote: string;
  onSelect: (key: string, field: string) => void;
  onApply: (selections: MappingSelections) => void;
  panelTypes?: string[];
  onApplyPanelTypes?: (types: string[]) => void;
  onPanelTypesRefused?: (message: string) => void;
}

interface MappingRow {
  key: string;
  header: string;
  fileNames: string[];
  fields: string[];
}

function buildRows(files: MappingFile[]): MappingRow[] {
  const rows = new Map<string, MappingRow>();
  for (const { name, inspection } of files) {
    if (!needsMapping(inspection)) continue;
    const fields = inspection.unmatched_canonical_fields;
    for (const { header, canonical_field } of inspection.columns) {
      if (canonical_field !== null) continue;
      const key = headerKey(header);
      const row = rows.get(key);
      if (row) {
        row.fileNames.push(name);
        row.fields.push(...fields.filter((field) => !row.fields.includes(field)));
      } else {
        rows.set(key, { key, header, fileNames: [name], fields: [...fields] });
      }
    }
  }
  return [...rows.values()];
}

function describeCoverage(
  files: MappingFile[],
  selections: MappingSelections,
): string {
  const inspected = files.flatMap(({ name, inspection }) => {
    if (!inspection) return [];
    const covered = Object.values(mappingFor(inspection, selections));
    const missing = inspection.unmatched_canonical_fields
      .filter((field) => !covered.includes(field))
      .join(", ");
    return [{ name, missing }];
  });
  const alike =
    inspected.length === files.length &&
    inspected.every(({ missing }) => missing === inspected[0]?.missing);
  const incomplete = inspected.filter(({ missing }) => missing !== "");

  if (incomplete.length === 0) {
    return alike
      ? "Every canonical field is covered."
      : `Every canonical field is covered in the ${inspected[0]?.name}.`;
  }
  return alike
    ? `Still missing: ${incomplete[0]?.missing}.`
    : incomplete
        .map(({ name, missing }) => `Still missing in the ${name}: ${missing}.`)
        .join(" ");
}

export function ColumnMappingPanel({
  files,
  selections,
  disabled = false,
  savedNote,
  onSelect,
  onApply,
  panelTypes,
  onApplyPanelTypes,
  onPanelTypesRefused,
}: ColumnMappingPanelProps) {
  const rows = buildRows(files);

  return (
    <section aria-labelledby="mapping-title" className="mapping-panel">
      <strong id="mapping-title">Map unrecognized columns</strong>
      <p aria-live="polite" className="mapping-panel__missing">
        {describeCoverage(files, selections)}
      </p>
      <SavedMappings
        disabled={disabled}
        files={files}
        note={savedNote}
        onApply={onApply}
        onApplyPanelTypes={onApplyPanelTypes}
        onPanelTypesRefused={onPanelTypesRefused}
        panelTypes={panelTypes}
        selections={selections}
      >
        {rows.length > 0 && (
          <ul className="mapping-panel__rows">
            {rows.map((row, index) => {
              const selectId = `mapping-select-${index}`;
              return (
                <li key={row.key} className="mapping-row">
                  <label htmlFor={selectId} title={row.header}>
                    <span className="mapping-row__header">{row.header}</span>
                    {row.fileNames.length < files.length && (
                      <span> ({row.fileNames.join(", ")})</span>
                    )}
                  </label>
                  <select
                    disabled={disabled}
                    id={selectId}
                    onChange={(event) => onSelect(row.key, event.target.value)}
                    value={selections[row.key] ?? ""}
                  >
                    <option value="">Don&apos;t map</option>
                    {row.fields.map((field) => (
                      <option key={field} value={field}>
                        {field}
                      </option>
                    ))}
                  </select>
                </li>
              );
            })}
          </ul>
        )}
      </SavedMappings>
    </section>
  );
}
