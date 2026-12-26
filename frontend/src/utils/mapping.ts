import type {
  ColumnMapping,
  InspectionResult,
  SavedMapping,
} from "../types/api";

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

export interface MappingFile {
  /** How the panel names the file when it has to tell two apart. */
  name: string;
  inspection: InspectionResult | null;
}

/** Whether a file can use every column of a saved mapping. */
export function fits(
  inspection: InspectionResult | null,
  mapping: ColumnMapping,
): boolean {
  return (
    inspection !== null &&
    Object.entries(mapping).every(([header, field]) =>
      canMap(inspection, headerKey(header), field),
    )
  );
}

/** Whether a saved mapping has a choice for the files that is not made yet. */
export function changesSomething(
  files: MappingFile[],
  selections: MappingSelections,
  mapping: ColumnMapping,
): boolean {
  return Object.entries(mapping).some(([header, field]) => {
    const key = headerKey(header);
    return (
      selections[key] !== field &&
      files.some(({ inspection }) => inspection && canMap(inspection, key, field))
    );
  });
}

function fileName(files: MappingFile[], name: string): string {
  return files.length > 1 ? `the ${name}` : "this file";
}

export function describeOffers(
  files: MappingFile[],
  offers: SavedMapping[],
): string {
  if (offers.length === 0) return "";
  const each = offers.map(({ name, mapping }) => {
    const fitted = files.filter(({ inspection }) => fits(inspection, mapping));
    const where =
      fitted.length > 1
        ? "both files"
        : fitted.map((file) => fileName(files, file.name)).join("");
    return `“${name}” fits ${where}.`;
  });
  return `${each.join(" ")} Apply ${offers.length > 1 ? "one" : "it"} to use it.`;
}

/**
 * The selections after a saved mapping is applied, and what to tell the user:
 * what it set, what it could not use in which file, and what it changed.
 */
export function applySaved(
  files: MappingFile[],
  selections: MappingSelections,
  { name, mapping }: SavedMapping,
): { selections: MappingSelections; report: string } {
  const next = { ...selections };
  const describe = ([header, field]: [string, string]) => `${header} as ${field}`;
  const inspected = files.flatMap(({ name: file, inspection }) =>
    inspection ? [{ file: fileName(files, file), inspection }] : [],
  );
  const usable = Object.entries(mapping).filter(([header, field]) =>
    inspected.some(({ inspection }) =>
      canMap(inspection, headerKey(header), field),
    ),
  );
  const changed: string[] = [];

  for (const [header, field] of usable) {
    const key = headerKey(header);
    const earlier = selections[key];
    if (earlier && earlier !== field) changed.push(`${header} was ${earlier}`);
    next[key] = field;
  }
  // A field that the saved mapping took from another header of the same file.
  const saved = new Set(usable.map(([header]) => headerKey(header)));
  for (const { inspection } of inspected) {
    const taken = usable
      .filter(([header, field]) => canMap(inspection, headerKey(header), field))
      .map(([, field]) => field);
    for (const [header, field] of Object.entries(mappingFor(inspection, next))) {
      const key = headerKey(header);
      if (saved.has(key) || !taken.includes(field)) continue;
      changed.push(`${header} was ${field} and is not mapped now`);
      delete next[key];
    }
  }

  const report = [
    usable.length > 0
      ? `Applied “${name}”: ${usable.map(describe).join(", ")}.`
      : `“${name}” changes nothing.`,
  ];
  for (const { file, inspection } of inspected) {
    const keys = inspection.columns.map(({ header }) => headerKey(header));
    const absent = Object.keys(mapping).filter(
      (header) => !keys.includes(headerKey(header)),
    );
    const unused = Object.entries(mapping).filter(
      ([header, field]) =>
        !absent.includes(header) && !canMap(inspection, headerKey(header), field),
    );
    if (absent.length > 0) report.push(`Not in ${file}: ${absent.join(", ")}.`);
    if (unused.length > 0) {
      report.push(
        `Not used, because ${file} already has a matching header: ${unused.map(describe).join(", ")}.`,
      );
    }
  }
  if (changed.length > 0) report.push(`Changed: ${changed.join(", ")}.`);
  return { selections: next, report: report.join(" ") };
}

/** The mapping of each file that has one, once when two files have the same. */
export function savableMappings(
  files: MappingFile[],
  selections: MappingSelections,
): { name: string; mapping: ColumnMapping }[] {
  const seen = new Set<string>();
  return files.flatMap(({ name, inspection }) => {
    const mapping = mappingFor(inspection, selections);
    const content = Object.entries(mapping)
      .map(([header, field]) => `${headerKey(header)}\n${field}`)
      .sort()
      .join("\n");
    if (content === "" || seen.has(content)) return [];
    seen.add(content);
    return [{ name, mapping }];
  });
}
