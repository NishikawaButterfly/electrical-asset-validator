import { ApiError } from "../api/client";
import { ENGLISH, type PageLanguage } from "../i18n/language";
import type { ValidationIssue } from "../types/api";

/** Return the types of the field, which has one on each line. */
export function parsePanelTypes(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((type) => type.trim())
    .filter((type) => type !== "");
}

/** Return the text of the field for these types. The API keeps no line break in a type. */
export function joinPanelTypes(types: string[]): string {
  return types.join("\n");
}

/**
 * Return a type as the API compares it: without regard to case, to repeated
 * spaces, or to the difference between a space, a hyphen and an underscore.
 */
export function panelTypeKey(type: string): string {
  return type.trim().split(/\s+/).join(" ").toLowerCase().replace(/[- ]/g, "_");
}

/**
 * State the panel types of a run. In English the words are those of the reports, in
 * services/reports.py of the backend.
 */
export function describePanelTypes(
  types: string[] | null | undefined,
  language: PageLanguage = ENGLISH,
): string {
  if (!types) return language.t("run.panelTypes.unrecorded");
  if (types.length === 0) return language.t("run.panelTypes.none");
  return language.t("run.panelTypes", { types });
}

/**
 * Return the type that an UNNAMED_PANEL_TYPE finding is about, as the field
 * takes it. A finding about a type that cannot be named has no value.
 */
export function unnamedPanelType(issue: ValidationIssue): string | null {
  return issue.rule === "UNNAMED_PANEL_TYPE" ? issue.value : null;
}

/** Say whether the API refused a request because of its panel types. */
export function refusedPanelTypes(error: unknown): error is ApiError {
  if (!(error instanceof ApiError) || error.status !== 422) return false;
  const answer = error.details;
  return (
    typeof answer === "object" &&
    answer !== null &&
    "field" in answer &&
    answer.field === "panel_types"
  );
}
