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
  deep_research_provider?: string;
  deep_research_model?: string;
  oauth_callback_url?: string;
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

/** Connection status reported for a configured MCP server. */
export type McpConnectionStatus =
  | "disconnected"
  | "connecting"
  | "connected"
  | "error";

/** Lifecycle status recorded on an MCP tool call. */
export type ToolCallStatus =
  | "pending_approval"
  | "running"
  | "complete"
  | "denied"
  | "error"
  | "cancelled";

/** Decision submitted for a pending tool approval prompt. */
export type ToolApprovalDecision = "allow_once" | "always" | "deny";

/** Serialized audit record for an MCP tool call attached to a message. */
export interface ToolCall {
  id: string;
  message_id: string;
  mcp_server_id: string | null;
  server_name: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  status: ToolCallStatus;
  result: string | null;
  error_detail: string | null;
  created_at: string;
  completed_at: string | null;
}

/** Supported MCP server transport types. */
export type McpTransport = "stdio" | "streamable_http";

/** Supported authentication modes for remote HTTP MCP servers. */
export type McpAuthType = "none" | "oauth";

/** Derived OAuth credential status returned by the backend. */
export type McpOAuthStatus = "none" | "pending" | "authorized" | "expired";

/** Configured MCP server returned by `/api/mcp/servers` (secrets masked). */
export interface McpServer {
  id: string;
  name: string;
  slug: string;
  transport: McpTransport;
  command: string | null;
  args: string[];
  env_keys: string[];
  url: string | null;
  header_keys: string[];
  auth_type: McpAuthType;
  oauth_scope: string | null;
  oauth_client_id: string | null;
  oauth_has_client_secret: boolean;
  oauth_status: McpOAuthStatus;
  enabled: boolean;
  status: McpConnectionStatus;
  tool_count: number;
  error_detail: string | null;
  created_at: string;
  updated_at: string;
}

/** Request payload for registering a new `stdio` or `streamable_http` MCP server. */
export interface McpServerCreateRequest {
  name: string;
  transport?: McpTransport;
  command?: string | null;
  args?: string[];
  env?: Record<string, string>;
  url?: string | null;
  headers?: Record<string, string>;
  auth_type?: McpAuthType;
  oauth_scope?: string | null;
  oauth_client_id?: string | null;
  oauth_client_secret?: string | null;
  enabled?: boolean;
}

/** Request payload for updating an existing MCP server (omitted secrets are preserved). */
export interface McpServerUpdateRequest {
  name?: string;
  command?: string | null;
  args?: string[];
  env?: Record<string, string>;
  url?: string | null;
  headers?: Record<string, string>;
  auth_type?: McpAuthType;
  oauth_scope?: string | null;
  oauth_client_id?: string | null;
  oauth_client_secret?: string | null;
  enabled?: boolean;
}

/** Payload returned when starting an OAuth 2.1 + PKCE sign-in flow. */
export interface McpOAuthStartResponse {
  authorization_url: string;
}

/** Metadata and JSON Schema for a tool discovered on an MCP server. */
export interface McpToolInfo {
  mcp_server_id: string;
  server_name: string;
  name: string;
  qualified_name: string;
  description: string;
  input_schema: Record<string, unknown>;
}

/** Saved 'Always allow' rule for a `(mcp_server_id, tool_name)` pair. */
export interface ToolApprovalRule {
  id: string;
  mcp_server_id: string;
  server_name: string;
  tool_name: string;
  created_at: string;
}

/** Response confirming a tool approval decision was accepted. */
export interface ToolApprovalDecisionResponse {
  approval_id: string;
  tool_call_id: string;
  decision: ToolApprovalDecision;
}

/** Ordered content segment stored inside a message's `blocks` array. */
export type MessageBlock =
  | { type: "thinking"; text: string }
  | { type: "text"; text: string }
  | { type: "tool_call"; tool_call_id: string };

/** Concatenate all plain `text` blocks of a message. */
export function getMessageText(blocks: MessageBlock[] | undefined): string {
  if (!blocks) {
    return "";
  }
  return blocks
    .filter((block): block is { type: "text"; text: string } => block.type === "text")
    .map((block) => block.text)
    .join("");
}

/** Serialized representation of a single user or assistant message. */
export interface Message {
  id: string;
  thread_id: string;
  role: "user" | "assistant";
  blocks: MessageBlock[];
  status: MessageStatus;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  thinking_tokens: number | null;
  estimated_cost_usd: number | null;
  tool_calls?: ToolCall[];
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

/** Supported chat execution modes sent to `POST /api/threads/{id}/messages`. */
export type ChatMode = "chat" | "deep_research";

/** Pending Deep Research plan awaiting user approval before web searches run. */
export interface PendingPlanApproval {
  approvalId: string;
  plan: string;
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
      event: "tool_approval_required";
      data: {
        approval_id: string;
        tool_call_id: string;
        message_id: string;
        mcp_server_id: string;
        server_name: string;
        tool_name: string;
        arguments: Record<string, unknown>;
      };
    }
  | {
      event: "tool_call_started";
      data: {
        tool_call_id: string;
        message_id: string;
        server_name: string;
        tool_name: string;
        arguments: Record<string, unknown>;
      };
    }
  | {
      event: "tool_call_completed";
      data: {
        tool_call_id: string;
        message_id: string;
        status: ToolCallStatus;
        result: string | null;
        error_detail: string | null;
      };
    }
  | {
      event: "research_plan_approval";
      data: {
        approval_id: string;
        message_id: string;
        plan: string;
      };
    }
  | {
      event: "research_plan_resolved";
      data: {
        approval_id: string;
        message_id: string;
        decision: ToolApprovalDecision | "cancelled";
      };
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
  "tool_approval_required",
  "tool_call_started",
  "tool_call_completed",
  "research_plan_approval",
  "research_plan_resolved",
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
    mode?: ChatMode;
    signal?: AbortSignal;
    onEvent: (event: StreamEvent) => void;
  },
): Promise<void> {
  const path = `/api/threads/${threadId}/messages`;
  const payload =
    options.mode === "deep_research"
      ? { content, mode: "deep_research" }
      : { content };
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    signal: options.signal,
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(payload),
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

/** List all configured MCP servers with live connection status and masked env keys. */
export function listMcpServers(signal?: AbortSignal): Promise<McpServer[]> {
  return fetchJson<McpServer[]>("/api/mcp/servers", { signal });
}

/** Register a new local `stdio` MCP server configuration. */
export function createMcpServer(
  request: McpServerCreateRequest,
): Promise<McpServer> {
  return fetchJson<McpServer>("/api/mcp/servers", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** Update an existing MCP server configuration. */
export function updateMcpServer(
  mcpServerId: string,
  request: McpServerUpdateRequest,
): Promise<McpServer> {
  return fetchJson<McpServer>(`/api/mcp/servers/${mcpServerId}`, {
    method: "PATCH",
    body: JSON.stringify(request),
  });
}

/** Disconnect and delete an MCP server configuration. */
export function deleteMcpServer(mcpServerId: string): Promise<void> {
  return fetchJson<void>(`/api/mcp/servers/${mcpServerId}`, {
    method: "DELETE",
  });
}

/** Launch an MCP server subprocess, run handshake, and discover its tools. */
export function connectMcpServer(mcpServerId: string): Promise<McpServer> {
  return fetchJson<McpServer>(`/api/mcp/servers/${mcpServerId}/connect`, {
    method: "POST",
  });
}

/** Stop a running MCP server subprocess without deleting its configuration. */
export function disconnectMcpServer(mcpServerId: string): Promise<McpServer> {
  return fetchJson<McpServer>(`/api/mcp/servers/${mcpServerId}/disconnect`, {
    method: "POST",
  });
}

/** Start an OAuth 2.1 + PKCE sign-in flow for a remote HTTP MCP server. */
export function startMcpOAuth(
  mcpServerId: string,
): Promise<McpOAuthStartResponse> {
  return fetchJson<McpOAuthStartResponse>(
    `/api/mcp/servers/${mcpServerId}/oauth/start`,
    { method: "POST" },
  );
}

/** List tools discovered on a connected MCP server. */
export function listMcpServerTools(
  mcpServerId: string,
  signal?: AbortSignal,
): Promise<McpToolInfo[]> {
  return fetchJson<McpToolInfo[]>(`/api/mcp/servers/${mcpServerId}/tools`, {
    signal,
  });
}

/** List all saved 'Always allow' tool approval rules. */
export function listToolApprovalRules(
  signal?: AbortSignal,
): Promise<ToolApprovalRule[]> {
  return fetchJson<ToolApprovalRule[]>("/api/mcp/rules", { signal });
}

/** Revoke a saved 'Always allow' tool approval rule. */
export function deleteToolApprovalRule(ruleId: string): Promise<void> {
  return fetchJson<void>(`/api/mcp/rules/${ruleId}`, {
    method: "DELETE",
  });
}

/** Submit a decision (`allow_once` | `always` | `deny`) for a pending tool call. */
export function submitToolApproval(
  approvalId: string,
  decision: ToolApprovalDecision,
): Promise<ToolApprovalDecisionResponse> {
  return fetchJson<ToolApprovalDecisionResponse>(
    `/api/approvals/${approvalId}`,
    {
      method: "POST",
      body: JSON.stringify({ decision }),
    },
  );
}

export { API_BASE_URL };
