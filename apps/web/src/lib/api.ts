/** Maximum allowed length for a thread title (mirrors backend validation). */
export const THREAD_TITLE_MAX_LENGTH = 50;

/** Maximum allowed length for a user message (mirrors backend validation). */
export const MESSAGE_CONTENT_MAX_LENGTH = 5000;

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

/** Token counts and estimated USD cost emitted by the SSE `usage` event. */
export interface UsageEventData {
  input_tokens: number;
  output_tokens: number;
  thinking_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number | null;
}

/** Response returned by `POST /api/runs/{runId}/cancel`. */
export interface RunCancelResponse {
  run_id: string;
  status: "cancelling";
}

/** Aggregated token counts and estimated USD cost returned by `GET /api/threads/{threadId}/usage`. */
export interface ThreadUsageResponse {
  thread_id: string;
  input_tokens: number;
  output_tokens: number;
  thinking_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  unpriced_messages: number;
}

/** Normalized SSE event emitted by `POST /api/threads/{threadId}/messages`. */
export type StreamEvent =
  | {
      event: "meta";
      data: {
        run_id: string;
        thread_id: string;
        user_message_id: string;
        assistant_message_id: string;
        model: string;
      };
    }
  | {
      event: "title";
      data: {
        thread_id: string;
        title: string;
      };
    }
  | {
      event: "thinking_delta";
      data: {
        delta: string;
      };
    }
  | {
      event: "text_delta";
      data: {
        delta: string;
      };
    }
  | {
      event: "usage";
      data: UsageEventData;
    }
  | {
      event: "done";
      data: {
        run_id: string;
        message_id: string;
        status: "complete" | "cancelled";
      };
    }
  | {
      event: "error";
      data: {
        run_id: string;
        message_id: string;
        detail: string;
      };
    };

const KNOWN_STREAM_EVENTS = new Set<StreamEvent["event"]>([
  "meta",
  "title",
  "thinking_delta",
  "text_delta",
  "usage",
  "done",
  "error",
]);

function parseSseFrame(rawFrame: string): StreamEvent | null {
  let eventName = "";
  const dataLines: string[] = [];

  for (const line of rawFrame.split("\n")) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    const colonIndex = line.indexOf(":");
    const field = colonIndex === -1 ? line : line.slice(0, colonIndex);
    let value = colonIndex === -1 ? "" : line.slice(colonIndex + 1);
    if (value.startsWith(" ")) {
      value = value.slice(1);
    }

    if (field === "event") {
      eventName = value;
    } else if (field === "data") {
      dataLines.push(value);
    }
  }

  if (!eventName || dataLines.length === 0) {
    return null;
  }
  if (!KNOWN_STREAM_EVENTS.has(eventName as StreamEvent["event"])) {
    return null;
  }

  const data = JSON.parse(dataLines.join("\n")) as unknown;
  return { event: eventName, data } as StreamEvent;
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

/**
 * Send a user message and consume the normalized SSE stream from
 * `POST /api/threads/{threadId}/messages`.
 *
 * Uses `fetch` + `ReadableStream` because native `EventSource` only supports GET.
 */
export async function streamThreadMessage(
  threadId: string,
  content: string,
  options: {
    signal?: AbortSignal;
    onEvent: (event: StreamEvent) => void;
  },
): Promise<void> {
  const path = `/api/threads/${threadId}/messages`;
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    signal: options.signal,
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({ content }),
  });

  if (!response.ok) {
    throw new ApiError(response.status, await extractErrorDetail(response, path));
  }
  if (!response.body) {
    throw new Error("Streaming response body is unavailable.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let sawTerminalEvent = false;

  const processFrame = (rawFrame: string) => {
    const parsed = parseSseFrame(rawFrame);
    if (!parsed) {
      return;
    }
    if (parsed.event === "done" || parsed.event === "error") {
      sawTerminalEvent = true;
    }
    options.onEvent(parsed);
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true });
      // Normalize CRLF so frame boundaries split consistently on "\n\n".
      buffer = buffer.replace(/\r\n/g, "\n");

      let boundaryIndex = buffer.indexOf("\n\n");
      while (boundaryIndex !== -1) {
        const frame = buffer.slice(0, boundaryIndex);
        buffer = buffer.slice(boundaryIndex + 2);
        processFrame(frame);
        boundaryIndex = buffer.indexOf("\n\n");
      }
    }

    buffer += decoder.decode();
    buffer = buffer.replace(/\r\n/g, "\n").trim();
    if (buffer) {
      processFrame(buffer);
    }
  } finally {
    reader.releaseLock();
  }

  if (!sawTerminalEvent && !options.signal?.aborted) {
    throw new Error("Stream ended unexpectedly before completion.");
  }
}

/** Request cancellation for an active generation run via `POST /api/runs/{runId}/cancel`. */
export function cancelRun(runId: string): Promise<RunCancelResponse> {
  return fetchJson<RunCancelResponse>(`/api/runs/${runId}/cancel`, {
    method: "POST",
  });
}

/** Fetch aggregated token usage and estimated USD cost via `GET /api/threads/{threadId}/usage`. */
export function getThreadUsage(
  threadId: string,
  signal?: AbortSignal,
): Promise<ThreadUsageResponse> {
  return fetchJson<ThreadUsageResponse>(`/api/threads/${threadId}/usage`, {
    signal,
  });
}

export { API_BASE_URL };
