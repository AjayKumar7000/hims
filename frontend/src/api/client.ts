/**
 * Small fetch wrapper.
 * - Sends the CSRF header on every state-changing request.
 * - On 401 it tries one silent token refresh, then retries once.
 * - Network failures become ApiError(status 0) so callers can save offline.
 */

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
  get isOffline() {
    return this.status === 0;
  }
}

function readCookie(name: string): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(name + "="))
    ?.split("=")[1];
}

async function ensureCsrf(): Promise<string> {
  let token = readCookie("hims_csrf");
  if (!token) {
    await fetch("/api/public/health", { credentials: "same-origin" });
    token = readCookie("hims_csrf");
  }
  return token ?? "";
}

let refreshing: Promise<boolean> | null = null;
let onSessionExpired: (() => void) | null = null;

export function setSessionExpiredHandler(fn: () => void) {
  onSessionExpired = fn;
}

export function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await fetch("/api/auth/refresh", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRF-Token": await ensureCsrf() },
        });
        return res.ok;
      } catch {
        return false;
      } finally {
        setTimeout(() => (refreshing = null), 0);
      }
    })();
  }
  return refreshing;
}

function messageFrom(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (d && typeof d === "object" && "message" in d) return String((d as { message: unknown }).message);
  }
  if (status === 413) return "The file is too large.";
  if (status >= 500) return "The server had a problem. Please try again.";
  return `Request failed (${status}).`;
}

type Opts = { json?: unknown; form?: FormData; retry?: boolean };

async function request<T>(method: string, url: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = {};
  let body: BodyInit | undefined;
  if (method !== "GET") headers["X-CSRF-Token"] = await ensureCsrf();
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form;
  }

  let res: Response;
  try {
    res = await fetch(url, { method, headers, body, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "You appear to be offline. Changes are kept on this device.");
  }

  const isAuthCall = url.startsWith("/api/auth/") && !url.startsWith("/api/auth/me");
  if (res.status === 401 && !isAuthCall && opts.retry !== false) {
    if (await refreshSession()) return request<T>(method, url, { ...opts, retry: false });
    onSessionExpired?.();
  }

  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = undefined;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
    throw new ApiError(res.status, messageFrom(res.status, data), detail);
  }
  return data as T;
}

export const api = {
  get: <T>(url: string) => request<T>("GET", url),
  post: <T>(url: string, json?: unknown) => request<T>("POST", url, { json: json ?? {} }),
  put: <T>(url: string, json: unknown) => request<T>("PUT", url, { json }),
  patch: <T>(url: string, json: unknown) => request<T>("PATCH", url, { json }),
  del: <T>(url: string) => request<T>("DELETE", url),
  upload: <T>(url: string, form: FormData) => request<T>("POST", url, { form }),
  ensureCsrf,
};
