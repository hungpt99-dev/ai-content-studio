// API client: session cookie auth + CSRF header, JSON error surfacing.
const CSRF_KEY = "studio_csrf";
const TOKEN_KEY = "studio_token";

export function getCsrf(): string {
  return sessionStorage.getItem(CSRF_KEY) || "";
}
export function setCsrf(token: string) {
  sessionStorage.setItem(CSRF_KEY, token);
}
export function getToken(): string {
  return sessionStorage.getItem(TOKEN_KEY) || "";
}
export function setToken(token: string) {
  sessionStorage.setItem(TOKEN_KEY, token);
}
export function clearSession() {
  sessionStorage.removeItem(CSRF_KEY);
  sessionStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  code?: string;
  detail?: unknown;
  constructor(status: number, body: any) {
    super(typeof body?.message === "string" ? body.message : `HTTP ${status}`);
    this.status = status;
    this.code = body?.code;
    this.detail = body?.detail;
  }
}

async function request(path: string, options: RequestInit = {}): Promise<any> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    const csrf = getCsrf();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const res = await fetch(path, { ...options, headers, credentials: "include" });
  if (res.status === 204) return null;
  const text = await res.text();
  let body: any = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = { message: text.slice(0, 500) };
    }
  }
  if (!res.ok) throw new ApiError(res.status, body);
  return body;
}

export const api = {
  get: (p: string) => request(p),
  post: (p: string, body?: any) => request(p, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  patch: (p: string, body?: any) => request(p, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }),
  put: (p: string, body?: any) => request(p, { method: "PUT", body: body ? JSON.stringify(body) : undefined }),
  delete: (p: string) => request(p, { method: "DELETE" }),
  upload: (p: string, form: FormData) => request(p, { method: "POST", body: form }),
};

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    const d = e.detail;
    if (d && typeof d === "object" && "message" in d) return String((d as any).message);
    if (typeof e.detail === "string") return e.detail;
    return e.message;
  }
  return (e as Error)?.message || "Unexpected error";
}
