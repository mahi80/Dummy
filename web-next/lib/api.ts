"use client";
/* Talking to the FastAPI console. Every page and action lives under /api and answers JSON. */

export class ApiError extends Error {
  constructor(public status: number, public body: Record<string, unknown>) {
    super(String(body?.message ?? body?.error ?? `HTTP ${status}`));
  }
}

let csrf: string | null = null;

export async function session(force = false): Promise<Session> {
  const res = await fetch("/api/session", { cache: "no-store", credentials: "same-origin" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`); // the server is asleep or restarting
  const data = (await res.json()) as Session;
  if (force || !csrf || data.csrf) csrf = data.csrf;
  return data;
}

async function handle(res: Response) {
  const type = res.headers.get("content-type") ?? "";
  const body: any = type.includes("application/json") ? await res.json() : {};
  if (res.status === 403 && !type.includes("application/json")) {
    // Blocked at the host's edge (its firewall), before reaching the app.
    body.message = "That message was blocked for safety before it reached us. Please say it in other words.";
  }
  if (res.status === 401) {
    const here = window.location.pathname + window.location.search;
    window.location.href = `/login?next=${encodeURIComponent(here)}`;
    throw new ApiError(401, body);
  }
  if (res.status === 403 && body?.redirect) {
    window.location.href = body.redirect;
    throw new ApiError(403, body);
  }
  if (!res.ok) throw new ApiError(res.status, body);
  return body;
}

export async function fetcher<T = any>(url: string): Promise<T> {
  return handle(await fetch(url, { cache: "no-store", credentials: "same-origin" }));
}

/** POST an action. Returns the page's fresh JSON, or {redirect}. */
export async function post<T = any>(url: string, data?: FormData | Record<string, string>): Promise<T> {
  if (!csrf) await session();
  let body: FormData;
  if (data instanceof FormData) body = data;
  else {
    body = new FormData();
    for (const [k, v] of Object.entries(data ?? {})) body.append(k, v);
  }
  const send = () =>
    fetch(url, { method: "POST", body, credentials: "same-origin", headers: { "X-CSRF-Token": csrf ?? "" } });
  let res = await send();
  if (res.status === 403) {
    // The session may have changed (a new sign-in): take its token and try once more.
    await session(true);
    res = await send();
  }
  return handle(res);
}

export type Session = {
  user: { id: string; name: string; email: string | null; provider: string; role: string } | null;
  role: "applicant" | "underwriter" | null;
  csrf: string;
  auth_mode: "demo" | "google";
  google_ready: boolean;
  domains: string[];
  staff_listed: boolean;
  is_underwriter: boolean;
  chat_model: boolean;
};
