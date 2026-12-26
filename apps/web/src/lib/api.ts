/** Maximum allowed length for a thread title (mirrors backend validation). */
export const THREAD_TITLE_MAX_LENGTH = 50;

/** Response returned by `GET /api/health`. */
export interface HealthResponse {
  status: string;
}

/** Non-secret runtime metadata returned by `GET /api/config`. */
export interface ConfigResponse {
  runtime_mode: "local" | "hosted";
  provider: string;
  model: string;
  features: Record<string, boolean>;
}

/** Metadata summary for a single conversation thread. */
export interface Thread {
  id: string;
  title: string;
  title_is_auto: boolean;
  created_at: string;
  updated_at: string;
}

/** Paginated collection of threads returned by `GET /api/threads`. */
export interface ThreadListResponse {
  items: Thread[];
  total: number;
  limit: number;
  offset: number;
}

/** Lifecycle status recorded on a persisted message. */
export type MessageStatus = "streaming" | "complete" | "cancelled" | "error";

/** Serialized representation of a single user or assistant message. */
export interface Message {
  id: string;
  thread_id: string;
  role: "user" | "assistant";
  content: string;
  thinking: string | null;
  status: MessageStatus;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  thinking_tokens: number | null;
  estimated_cost_usd: number | null;
  created_at: string;
}

/** Paginated collection of messages returned by `GET /api/threads/{id}/messages`. */
export interface MessageListResponse {
  items: Message[];
  total: number;
  limit: number;
  offset: number;
}

/** Typed error thrown when the backend responds with a non-2xx HTTP status. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function extractErrorDetail(response: Response, path: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
  } catch {
    // Non-JSON error response; fall back to HTTP status summary below.
  }
  return `Request failed (${response.status}): ${path}`;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await extractErrorDetail(response, path));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

/** Fetch backend liveness status from `GET /api/health`. */
export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return fetchJson<HealthResponse>("/api/health", { signal });
}

/** Fetch non-secret runtime mode, provider, model, and feature flags from `GET /api/config`. */
export function getConfig(signal?: AbortSignal): Promise<ConfigResponse> {
  return fetchJson<ConfigResponse>("/api/config", { signal });
}

/** List threads ordered by recent activity, optionally filtered by search query. */
export function listThreads(options?: {
  q?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}): Promise<ThreadListResponse> {
  const params = new URLSearchParams();
  if (options?.q?.trim()) {
    params.set("q", options.q.trim());
  }
  if (options?.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  if (options?.offset !== undefined) {
    params.set("offset", String(options.offset));
  }
  const qs = params.toString();
  return fetchJson<ThreadListResponse>(`/api/threads${qs ? `?${qs}` : ""}`, {
    signal: options?.signal,
  });
}

/** Create a new thread via `POST /api/threads`. */
export function createThread(title?: string): Promise<Thread> {
  const body = title?.trim() ? { title: title.trim() } : {};
  return fetchJson<Thread>("/api/threads", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** Fetch metadata for a single thread via `GET /api/threads/{threadId}`. */
export function getThread(threadId: string, signal?: AbortSignal): Promise<Thread> {
  return fetchJson<Thread>(`/api/threads/${threadId}`, { signal });
}

/** List chronological messages for a thread via `GET /api/threads/{threadId}/messages`. */
export function listThreadMessages(
  threadId: string,
  options?: { limit?: number; offset?: number; signal?: AbortSignal },
): Promise<MessageListResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  if (options?.offset !== undefined) {
    params.set("offset", String(options.offset));
  }
  const qs = params.toString();
  return fetchJson<MessageListResponse>(
    `/api/threads/${threadId}/messages${qs ? `?${qs}` : ""}`,
    { signal: options?.signal },
  );
}

/** Rename a thread via `PATCH /api/threads/{threadId}`. */
export function modifyThread(threadId: string, title: string): Promise<Thread> {
  return fetchJson<Thread>(`/api/threads/${threadId}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

/** Delete a thread and its messages via `DELETE /api/threads/{threadId}`. */
export function deleteThread(threadId: string): Promise<void> {
  return fetchJson<void>(`/api/threads/${threadId}`, {
    method: "DELETE",
  });
}

export { API_BASE_URL };
