export interface ApiConfig {
  auth_required: boolean;
  retention_minutes?: number;
}

export type IssueSeverity = "error" | "warning" | "info";

export interface ValidationIssue {
  id: string | number;
  severity: IssueSeverity;
  rule: string;
  row: number | null;
  asset_tag: string | null;
  field: string | null;
  value: string | null;
  message: string;
  suggestion: string | null;
}

export interface ValidationMetrics {
  total_rows: number;
  valid_rows: number;
  issue_count: number;
  returned_issue_count: number;
  issues_truncated: boolean;
  error_count: number;
  warning_count: number;
  info_count: number;
}

export interface DownloadUrls {
  excel: string;
  pdf: string;
}

export interface ValidationResult {
  id: string;
  filename: string;
  created_at: string;
  software_version: string | null;
  quality_score: number;
  // Whether the validation found no error, which is what the API decides it by.
  can_be_accepted: boolean;
  // Null for a run made before the panel types were stored.
  panel_types?: string[] | null;
  metrics: ValidationMetrics;
  issues: ValidationIssue[];
  download_urls: DownloadUrls;
}

export interface ValidationSummary {
  id: string;
  filename: string;
  created_at: string;
  software_version: string | null;
  quality_score: number;
  can_be_accepted: boolean;
  panel_types?: string[] | null;
  metrics: ValidationMetrics;
}

export interface InspectedColumn {
  header: string;
  canonical_field: string | null;
}

export interface InspectionResult {
  filename: string;
  columns: InspectedColumn[];
  unmatched_canonical_fields: string[];
}

export type ColumnMapping = Record<string, string>;

export interface ComparisonAsset {
  asset_tag: string;
  row: number;
}

export interface FieldChange {
  field: string;
  before: string | number | boolean | null;
  after: string | number | boolean | null;
}

export interface ChangedAsset {
  asset_tag: string;
  changes: FieldChange[];
}

export interface ComparisonSummary {
  added: number;
  removed: number;
  changed: number;
  unchanged: number;
}

export interface ComparisonHistoryItem {
  id: string;
  before_filename: string;
  after_filename: string;
  created_at: string;
  software_version: string | null;
  summary: ComparisonSummary;
}

export interface ComparisonResult extends ComparisonHistoryItem {
  added: ComparisonAsset[];
  removed: ComparisonAsset[];
  changed: ChangedAsset[];
  download_urls: DownloadUrls;
}

export type RunSummary =
  | (ValidationSummary & { kind: "validation" })
  | (ComparisonHistoryItem & { kind: "comparison" });

export type RunKind = RunSummary["kind"];

export type ReportFormat = "xlsx" | "pdf";

export interface SavedMapping {
  id: string;
  name: string;
  mapping: ColumnMapping;
  panel_types?: string[];
  created_at: string;
  updated_at: string;
}
