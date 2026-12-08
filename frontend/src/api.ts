export type EngineState = "unavailable" | "loading" | "ready" | "failed";
export interface EngineStatus { name: string; state: EngineState; detail: string; checked_at: string }
export interface Readiness { state: EngineState; conversation_enabled: boolean; engines: EngineStatus[] }
export interface Health { state: string; version: string; database: { state: string; schema_version: number; journal_mode: string; sqlite_version: string } }

export class ApiError extends Error {
  constructor(public status: number, message: string, public currentVersion?: number) { super(message); }
}
export async function request<T>(path: string, signal?: AbortSignal, method = "GET", body?: unknown,timeoutMs=15000): Promise<T> {
  const timeout=AbortSignal.timeout(timeoutMs);
  const response = await fetch(path, { method, signal:signal?AbortSignal.any([signal,timeout]):timeout, headers: body === undefined ? undefined : { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = typeof data.detail === "string" ? data.detail : Array.isArray(data.detail) ? data.detail.map((e: { msg: string }) => e.msg).join("; ") : `Local service returned ${response.status}.`;
    throw new ApiError(response.status, detail, data.current_version);
  }
  return response.json() as Promise<T>;
}

