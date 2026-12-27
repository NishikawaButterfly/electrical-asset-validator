import type {
  ApiConfig,
  ColumnMapping,
  ComparisonHistoryItem,
  ComparisonResult,
  InspectionResult,
  ReportFormat,
  RunKind,
  SavedMapping,
  ValidationResult,
  ValidationSummary,
} from "../types/api";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const API_ROOT = `${API_BASE_URL}/api/v1`;
const TOKEN_STORAGE_KEY = "eav_api_token";

export function getStoredApiToken(): string {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY) ?? "";
  } catch {
    // Storage can be unavailable (private browsing, blocked cookies).
    return "";
  }
}

export function setStoredApiToken(token: string): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Without storage the token simply does not survive a reload.
  }
}

function authHeaders(): Record<string, string> {
  // The backend ignores the header on open deployments, so it is safe to
  // send whenever a token is stored.
  const token = getStoredApiToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export class ApiError extends Error {
  readonly status: number;
  readonly details?: unknown;

  constructor(message: string, status: number, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  let details: unknown;

  try {
    details = await response.json();
  } catch {
    details = undefined;
  }

  const detail =
    typeof details === "object" &&
    details !== null &&
    "detail" in details &&
    typeof details.detail === "string"
      ? details.detail
      : undefined;

  return new ApiError(
    detail || `The request failed with status ${response.status}.`,
    response.status,
    details,
  );
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(`${API_ROOT}${path}`, {
    ...init,
    // The session cookie scopes stored runs to this browser session.
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...authHeaders(),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    throw await parseError(response);
  }

  return response;
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await request(path, init);
  return (await response.json()) as T;
}

function appendMapping(
  body: FormData,
  field: string,
  mapping?: ColumnMapping,
): void {
  if (mapping && Object.keys(mapping).length > 0) {
    body.append(field, JSON.stringify(mapping));
  }
}

export const api = {
  getConfig(signal?: AbortSignal): Promise<ApiConfig> {
    return requestJson<ApiConfig>("/config", { signal });
  },

  listValidations(signal?: AbortSignal): Promise<ValidationSummary[]> {
    return requestJson<ValidationSummary[]>("/validations", { signal });
  },

  getValidation(id: string, signal?: AbortSignal): Promise<ValidationResult> {
    return requestJson<ValidationResult>(
      `/validations/${encodeURIComponent(id)}`,
      { signal },
    );
  },

  createValidation(
    file: File,
    mapping?: ColumnMapping,
    panelTypes: string[] = [],
    signal?: AbortSignal,
  ): Promise<ValidationResult> {
    const body = new FormData();
    body.append("file", file);
    appendMapping(body, "mapping", mapping);
    if (panelTypes.length > 0) {
      body.append("panel_types", JSON.stringify(panelTypes));
    }

    return requestJson<ValidationResult>("/validations", {
      method: "POST",
      body,
      signal,
    });
  },

  createInspection(
    file: File,
    signal?: AbortSignal,
  ): Promise<InspectionResult> {
    const body = new FormData();
    body.append("file", file);

    return requestJson<InspectionResult>("/inspections", {
      method: "POST",
      body,
      signal,
    });
  },

  createComparison(
    beforeFile: File,
    afterFile: File,
    beforeMapping?: ColumnMapping,
    afterMapping?: ColumnMapping,
    signal?: AbortSignal,
  ): Promise<ComparisonResult> {
    const body = new FormData();
    body.append("before_file", beforeFile);
    body.append("after_file", afterFile);
    appendMapping(body, "before_mapping", beforeMapping);
    appendMapping(body, "after_mapping", afterMapping);

    return requestJson<ComparisonResult>("/comparisons", {
      method: "POST",
      body,
      signal,
    });
  },

  listComparisons(signal?: AbortSignal): Promise<ComparisonHistoryItem[]> {
    return requestJson<ComparisonHistoryItem[]>("/comparisons", { signal });
  },

  getComparison(id: string, signal?: AbortSignal): Promise<ComparisonResult> {
    return requestJson<ComparisonResult>(
      `/comparisons/${encodeURIComponent(id)}`,
      { signal },
    );
  },

  listMappings(signal?: AbortSignal): Promise<SavedMapping[]> {
    return requestJson<SavedMapping[]>("/mappings", { signal });
  },

  saveMapping(
    name: string,
    mapping: ColumnMapping,
    replace: boolean,
    // Left out, a mapping that is replaced keeps the panel types it has.
    panelTypes?: string[],
  ): Promise<SavedMapping> {
    return requestJson<SavedMapping>("/mappings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, mapping, replace, panel_types: panelTypes }),
    });
  },

  async deleteMapping(id: string): Promise<void> {
    await request(`/mappings/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  reportUrl(kind: RunKind, id: string, format: ReportFormat): string {
    return `${API_ROOT}/${kind}s/${encodeURIComponent(id)}/report.${format}`;
  },

  async downloadReport(
    kind: RunKind,
    id: string,
    format: ReportFormat,
  ): Promise<Blob> {
    const response = await fetch(this.reportUrl(kind, id, format), {
      credentials: "include",
      headers: {
        Accept:
          format === "pdf"
            ? "application/pdf"
            : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ...authHeaders(),
      },
    });

    if (!response.ok) {
      throw await parseError(response);
    }

    return response.blob();
  },
};

export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }

  if (error instanceof TypeError) {
    return "The validation service could not be reached. Check the API connection and try again.";
  }

  return "Something went wrong. Please try again.";
}
