import type { ColumnMapping, InspectionResult } from "../types/api";

/** The canonical field chosen for each header, by the key of the header. */
export type MappingSelections = Record<string, string>;

/**
 * Two headers with the same key are one header to the API, which ignores
 * case and reads spaces and hyphens as underscores.
 */
export function headerKey(header: string): string {
  return header.trim().toLowerCase().replace(/[\s_-]+/g, "_");
}

/** Whether a file has this header unrecognized and still lacks the field. */
function canMap(
  inspection: InspectionResult,
  key: string,
  field: string,
): boolean {
  return (
    inspection.unmatched_canonical_fields.includes(field) &&
    inspection.columns.some(
      (column) =>
        column.canonical_field === null && headerKey(column.header) === key,
    )
  );
}

/** The part of the selections that applies to one file, by its own headers. */
export function mappingFor(
  inspection: InspectionResult | null,
  selections: MappingSelections,
): ColumnMapping {
  const mapping: ColumnMapping = {};
  for (const { header } of inspection?.columns ?? []) {
    const key = headerKey(header);
    const field = selections[key];
    if (inspection && field && canMap(inspection, key, field)) {
      mapping[header] = field;
    }
  }
  return mapping;
}

/** The selections that still apply to the file that stays. */
export function selectionsFor(
  inspection: InspectionResult | null,
  selections: MappingSelections,
): MappingSelections {
  return Object.fromEntries(
    Object.entries(mappingFor(inspection, selections)).map(
      ([header, field]) => [headerKey(header), field],
    ),
  );
}

export function needsMapping(
  inspection: InspectionResult | null,
): inspection is InspectionResult {
  return (
    inspection !== null && inspection.unmatched_canonical_fields.length > 0
  );
}
