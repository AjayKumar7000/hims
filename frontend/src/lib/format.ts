import type { AdmissionStatus } from "../api/types";

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso);
  return d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

/** ISO string -> value for <input type="datetime-local"> in local time. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function fromLocalInput(value: string): string | null {
  return value ? new Date(value).toISOString() : null;
}

export const STATUS_LABEL: Record<AdmissionStatus, string> = {
  DRAFT: "Draft",
  IN_PROGRESS: "In Progress",
  READY_FOR_REVIEW: "Ready for Review",
  FINALISED: "Finalised",
  DISCHARGED: "Discharged",
};

export const STATUS_COLOR: Record<AdmissionStatus, string> = {
  DRAFT: "bg-slate-100 text-slate-700",
  IN_PROGRESS: "bg-amber-100 text-amber-800",
  READY_FOR_REVIEW: "bg-sky-100 text-sky-800",
  FINALISED: "bg-emerald-100 text-emerald-800",
  DISCHARGED: "bg-violet-100 text-violet-800",
};

export const SEVERITY_COLOR: Record<string, string> = {
  Stable: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  Moderate: "bg-amber-50 text-amber-700 ring-amber-200",
  Severe: "bg-red-50 text-red-700 ring-red-200",
};

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
