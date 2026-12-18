import type { components, paths } from "./api.generated";

type Schemas = components["schemas"];
export type CompanyCase = Schemas["CompanyView"];
export type CompanyMeta = Pick<CompanyCase, "company" | "symbol" | "universe" | "sector">;
export type SaveCase = Schemas["CompanyCase"];
export type Statement = Schemas["StatementView"];
export type Universe = CompanyMeta["universe"];
export type Basis = Statement["basis"];
export type Priority = Schemas["CaseSummary"]["priority"];
export type CompanyType = CompanyCase["company_type"];
export type AltmanVariant = NonNullable<CompanyCase["altman_variant"]>;
export type ReasonCode = Schemas["Issue"];
export type MarketEquity = Schemas["MarketEquity"];
export type SourceTrace = Schemas["SourceCell"];
export type FinancialInput = Schemas["FinancialInput"];
export type Summary = Schemas["CaseSummary"];
export type Ratio = Schemas["Ratio"];
export type AltmanResult = Schemas["AltmanResult"];
export type FinancialInterpretation = Schemas["FinancialInterpretation"];
export type Period = Schemas["Period"];
export type Benford = Schemas["Benford"];
export type StatementDigits = Schemas["StatementDigits"];
export type Detail = Schemas["CaseDetail"];
export type FieldCatalog = Schemas["FieldCatalog"];
export type Preview = Schemas["ExcelPreview"];
export type WorkbookBlock = Schemas["WorkbookBlock"];
export type StagedPreview = Schemas["StagedPreview"];
export type StagedConfirmation = paths["/api/import/workbooks/confirm"]["post"]["requestBody"]["content"]["application/json"];
export type RevisionPage = Schemas["RevisionPage"];
export type RevisionEntry = Schemas["RevisionEntry"];
export type RevisionField = Schemas["RevisionField"];

export const HOSTED_WORKSPACE = process.env.FINFORENSICS_FRONTEND_MODE === "competition-hosted";
export const API = HOSTED_WORKSPACE ? "" :
  (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, readonly code?: string, readonly diagnostic?: unknown, readonly retryAfter?: number) {
    super(message);
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(API + path, init);
  } catch {
    throw new Error("Could not reach the FastAPI server. Check that it is running.");
  }
  if (!response.ok) {
    if (HOSTED_WORKSPACE && response.status === 401) window.location.assign("/access");
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    const messages = Array.isArray(detail) ? detail.slice(0, 4).flatMap((item: unknown) => {
      if (!item || typeof item !== "object" || !("msg" in item) || typeof item.msg !== "string") return [];
      return [("loc" in item && Array.isArray(item.loc) ? item.loc.join(" › ") + " " : "") + item.msg];
    }) : [];
    const retry = response.headers.get("Retry-After");
    throw new ApiError((typeof detail === "string" ? detail : messages.join(" · ")) ||
      "The request failed (" + response.status + ").", typeof payload?.code === "string" ? payload.code : undefined,
      payload?.diagnostic, retry && /^\d{1,5}$/.test(retry) ? Number(retry) : undefined);
  }
  return response.json() as Promise<T>;
}

export function json(method: "POST" | "PUT", value: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) };
}

export function upload(file: File, fields: Record<string, string> = {}) {
  const body = new FormData();
  body.append("file", file);
  Object.entries(fields).forEach(([key, value]) => body.append(key, value));
  return { method: "POST", body };
}

export function uploadBatch(files: File[], previousUploadId?: string): RequestInit {
  const body = new FormData();
  files.forEach(file => body.append("files", file));
  if (previousUploadId) body.append("previous_upload_id", previousUploadId);
  return { method: "POST", body };
}

export const currency = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
export const fixed = (value: number | null | undefined, digits = 2) =>
  value == null || !Number.isFinite(value) ? "—" :
    Math.abs(value) >= 1e9 || (value !== 0 && Math.abs(value) < 10 ** -digits / 2) ? value.toExponential(digits) : value.toFixed(digits);

export function formatRatio(value: number | null, unit: string) {
  if (value === null || !Number.isFinite(value)) return "—";
  if (unit === "crores") return currency.format(value) + " crore";
  if (unit === "percent" || unit === "percentage_points") {
    const [mantissa, exponent] = value.toExponential(2).split("e");
    const percentage = Number.isFinite(value * 100) ? fixed(value * 100, 2) : mantissa + "e+" + (Number(exponent) + 2);
    return percentage + (unit === "percent" ? "%" : " pp");
  }
  if (unit === "days") return fixed(value, 1) + " days";
  return fixed(value, 3) + "×";
}

export function downloadCsv(filename: string, rows: (string | number | boolean | null | undefined)[][]) {
  const content = rows.map(row => row.map(cell => {
    let value = String(cell ?? "");
    if (typeof cell === "string" && /^[\s\uFEFF]*[=+\-@]/.test(value)) value = "'" + value;
    return '"' + value.replaceAll('"', '""') + '"';
  }).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\uFEFF", content], { type: "text/csv;charset=utf-8" }));
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
