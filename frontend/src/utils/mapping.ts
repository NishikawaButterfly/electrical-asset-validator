import type { Said, TextKey } from "../i18n/language";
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

/** Which file of the form it is. The language file has the words for each. */
export type FileRole = "file" | "before file" | "after file";

export interface MappingFile {
  /** How the panel tells the file from the other when there are two. */
  name: FileRole;
  inspection: InspectionResult | null;
}

/** The words for a file where two are told apart. One file alone is not named. */
export const FILE_NAMES: Record<Exclude<FileRole, "file">, TextKey> = {
  "before file": "mapping.file.before",
  "after file": "mapping.file.after",
};

/** How a sentence names a file: the only one of the form, or one of two. */
type Place = "this" | "before" | "after";

const FITS: Record<Place, TextKey> = {
  this: "saved.fits.this",
  before: "saved.fits.before",
  after: "saved.fits.after",
};
const ABSENT: Record<Place, TextKey> = {
  this: "saved.absent.this",
  before: "saved.absent.before",
  after: "saved.absent.after",
};
const UNUSED: Record<Place, TextKey> = {
  this: "saved.unused.this",
  before: "saved.unused.before",
  after: "saved.unused.after",
};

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

function placeOf(files: MappingFile[], name: FileRole): Place {
  if (files.length < 2 || name === "file") return "this";
  return name === "before file" ? "before" : "after";
}

/** The sentences that offer the saved mappings that fit, each with its key and values. */
export function describeOffers(
  files: MappingFile[],
  offers: SavedMapping[],
): Said[] {
  if (offers.length === 0) return [];
  const each = offers.flatMap(({ name, mapping }): Said[] => {
    const fitted = files.filter(({ inspection }) => fits(inspection, mapping));
    if (fitted.length > 1) return [{ key: "saved.fits.both", values: { name } }];
    return fitted.map((file) => ({
      key: FITS[placeOf(files, file.name)],
      values: { name },
    }));
  });
  return [
    ...each,
    { key: offers.length > 1 ? "saved.offer.several" : "saved.offer.one" },
  ];
}

/**
 * The selections after a saved mapping is applied, and what to tell the user:
 * what it set, what it could not use in which file, and what it changed.
 */
export function applySaved(
  files: MappingFile[],
  selections: MappingSelections,
  { name, mapping }: SavedMapping,
): { selections: MappingSelections; report: Said[] } {
  const next = { ...selections };
  const describe = ([header, field]: [string, string]): Said => ({
    key: "saved.pair",
    values: { header, field },
  });
  const inspected = files.flatMap(({ name: file, inspection }) =>
    inspection ? [{ file: placeOf(files, file), inspection }] : [],
  );
  const usable = Object.entries(mapping).filter(([header, field]) =>
    inspected.some(({ inspection }) =>
      canMap(inspection, headerKey(header), field),
    ),
  );
  const changed: Said[] = [];

  for (const [header, field] of usable) {
    const key = headerKey(header);
    const earlier = selections[key];
    if (earlier && earlier !== field) {
      changed.push({ key: "saved.changed.was", values: { header, field: earlier } });
    }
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
      changed.push({ key: "saved.changed.unmapped", values: { header, field } });
      delete next[key];
    }
  }

  const report: Said[] = [
    usable.length > 0
      ? { key: "saved.applied", values: { name, pairs: usable.map(describe) } }
      : { key: "saved.unchanged", values: { name } },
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
    if (absent.length > 0) {
      report.push({ key: ABSENT[file], values: { headers: absent } });
    }
    if (unused.length > 0) {
      report.push({ key: UNUSED[file], values: { pairs: unused.map(describe) } });
    }
  }
  if (changed.length > 0) {
    report.push({ key: "saved.changed", values: { changes: changed } });
  }
  return { selections: next, report };
}

/** The mapping of each file that has one, once when two files have the same. */
export function savableMappings(
  files: MappingFile[],
  selections: MappingSelections,
): { name: FileRole; mapping: ColumnMapping }[] {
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
