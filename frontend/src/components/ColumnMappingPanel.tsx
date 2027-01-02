import { useLanguage, type Said, type TextKey } from "../i18n/language";
import {
  FILE_NAMES,
  headerKey,
  mappingFor,
  needsMapping,
  type FileRole,
  type MappingFile,
  type MappingSelections,
} from "../utils/mapping";
import { SavedMappings } from "./SavedMappings";

const COVERED: Record<FileRole, TextKey> = {
  file: "mapping.covered",
  "before file": "mapping.covered.before",
  "after file": "mapping.covered.after",
};
const MISSING: Record<FileRole, TextKey> = {
  file: "mapping.missing",
  "before file": "mapping.missing.before",
  "after file": "mapping.missing.after",
};

interface ColumnMappingPanelProps {
  files: MappingFile[];
  selections: MappingSelections;
  disabled?: boolean;
  savedNote: Said[];
  onSelect: (key: string, field: string) => void;
  onApply: (selections: MappingSelections) => void;
  panelTypes?: string[];
  onApplyPanelTypes?: (types: string[]) => void;
  onPanelTypesRefused?: (error: unknown) => void;
}

interface MappingRow {
  key: string;
  header: string;
  fileNames: FileRole[];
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
): Said[] {
  const inspected = files.flatMap(({ name, inspection }) => {
    if (!inspection) return [];
    const covered = Object.values(mappingFor(inspection, selections));
    const missing = inspection.unmatched_canonical_fields.filter(
      (field) => !covered.includes(field),
    );
    return [{ name, missing }];
  });
  const same = (one: string[], other: string[]) => one.join("\n") === other.join("\n");
  const alike =
    inspected.length === files.length &&
    inspected.every(({ missing }) => same(missing, inspected[0].missing));
  const incomplete = inspected.filter(({ missing }) => missing.length > 0);

  if (incomplete.length === 0) {
    return [{ key: alike ? "mapping.covered" : COVERED[inspected[0]?.name ?? "file"] }];
  }
  return alike
    ? [{ key: "mapping.missing", values: { fields: incomplete[0].missing } }]
    : incomplete.map(({ name, missing }) => ({
        key: MISSING[name],
        values: { fields: missing },
      }));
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
  const language = useLanguage();
  const { t } = language;
  const rows = buildRows(files);

  return (
    <section aria-labelledby="mapping-title" className="mapping-panel">
      <strong id="mapping-title">{t("mapping.title")}</strong>
      <p aria-live="polite" className="mapping-panel__missing">
        {describeCoverage(files, selections).map(language.say).join(language.gap)}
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
                    {/* A header of the file keeps its own direction in every page. */}
                    <bdi className="mapping-row__header">{row.header}</bdi>
                    {row.fileNames.length < files.length && (
                      <span>
                        {language.gap}
                        {t("mapping.row.files", {
                          files: row.fileNames.flatMap((name) =>
                            name === "file" ? [] : [{ key: FILE_NAMES[name] }],
                          ),
                        })}
                      </span>
                    )}
                  </label>
                  <select
                    disabled={disabled}
                    id={selectId}
                    onChange={(event) => onSelect(row.key, event.target.value)}
                    value={selections[row.key] ?? ""}
                  >
                    <option value="">{t("mapping.skip")}</option>
                    {row.fields.map((field) => (
                      // A canonical field is an identifier: it is the same in every language.
                      <option dir="ltr" key={field} value={field}>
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
