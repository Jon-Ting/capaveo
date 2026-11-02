// Thin fetch wrapper for the FastAPI backend. Always sends the auth cookie.

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// A 401 on these auth paths is expected (no/invalid cookie) and handled by the
// caller as "logged out", so it must not trigger the expired-session redirect.
const AUTH_PATHS = ["/auth/me", "/auth/login"];

// Registered once by Providers. Fires when a data request gets a 401, i.e. the
// cookie expired mid-session. Clears the session and sends the user to login.
let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

function notifyUnauthorized(path: string): void {
  if (!AUTH_PATHS.some((p) => path.startsWith(p))) onUnauthorized?.();
}

/**
 * FastAPI's error `detail` as readable text, or null if it has none. A 422 sends
 * a list of pydantic errors: join their `msg`, dropping the "Value error, "
 * prefix pydantic adds to errors raised in our own validators.
 */
function detailMessage(detail: unknown): string | null {
  if (typeof detail === "string") return detail || null;
  if (!Array.isArray(detail)) return null;
  const msgs = detail
    .map((item: { msg?: unknown } | null) => item?.msg)
    .filter((msg): msg is string => typeof msg === "string" && msg !== "")
    .map((msg) => msg.replace(/^Value error, /, ""));
  return msgs.length > 0 ? msgs.join("; ") : null;
}

/** Build an ApiError from a failed response, preferring the backend's message. */
async function errorFromResponse(res: Response): Promise<ApiError> {
  let detail: unknown;
  try {
    detail = (await res.json())?.detail;
  } catch {
    // non-JSON error body; fall back to the status text
  }
  const fallback = res.statusText || `Request failed (${res.status})`;
  return new ApiError(res.status, detailMessage(detail) ?? fallback);
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    credentials: "include", // httpOnly auth cookie is cross-origin
    headers: {
      "Content-Type": "application/json",
      ...(options.headers ?? {}),
    },
  });

  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized(path);
    throw await errorFromResponse(res);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

/** Upload a file as multipart/form-data (sends the auth cookie). */
export async function uploadFile<T>(path: string, file: File, fieldName = "file"): Promise<T> {
  const form = new FormData();
  form.append(fieldName, file);
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    credentials: "include",
    body: form, // let the browser set the multipart boundary
  });
  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized(path);
    throw await errorFromResponse(res);
  }
  return res.json() as Promise<T>;
}

/** Download a file from the API (sends the auth cookie), triggering a browser save. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const res = await fetch(`${API_URL}${path}`, { credentials: "include" });
  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized(path);
    throw new ApiError(res.status, res.statusText);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  get: <T>(path: string) => request<T>(path, { method: "GET" }),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PUT", body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};
