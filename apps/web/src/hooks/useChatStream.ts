import { useCallback, useEffect, useRef, useState } from "react";
import {
  type ChatMode,
  type Message,
  type MessageBlock,
  type PendingPlanApproval,
  type Thread,
  type ToolApprovalDecision,
  type ToolCall,
  cancelRun,
  streamThreadMessage,
  submitToolApproval,
} from "../lib/api";
import type { CreateThreadOptions } from "./useThreads";

/** Draft text restored into the composer after a pre-stream send failure. */
export interface RestoredDraft {
  token: number;
  text: string;
}

/** Dependencies required by `useChatStream` to coordinate threads and messages. */
export interface UseChatStreamOptions {
  activeThreadId: string | null;
  connected: boolean;
  createNewThread: (options?: CreateThreadOptions) => Promise<Thread | null>;
  applyAutoTitle: (threadId: string, title: string) => void;
  touchThread: (threadId: string) => void;
  appendMessages: (items: Message[]) => void;
  updateMessage: (
    messageId: string,
    updater: (message: Message) => Message,
  ) => void;
  removeMessages: (messageIds: string[]) => void;
  skipNextFetchFor: (threadId: string) => void;
  onUsageUpdated?: () => void;
  onApprovalRuleSaved?: () => void;
}

/** Return shape of the `useChatStream` hook. */
export interface UseChatStreamResult {
  isStreaming: boolean;
  isStopping: boolean;
  streamingMessageId: string | null;
  streamError: string | null;
  errorByMessageId: Record<string, string>;
  pendingApprovalsByToolCallId: Record<string, string>;
  pendingPlanApprovalByMessageId: Record<string, PendingPlanApproval>;
  submittingApprovalId: string | null;
  restoredDraft: RestoredDraft | null;
  sendMessage: (content: string, mode?: ChatMode) => Promise<boolean>;
  stopStream: () => Promise<void>;
  approveToolCall: (
    toolCallId: string,
    approvalId: string,
    decision: ToolApprovalDecision,
  ) => Promise<void>;
  respondToPlanApproval: (
    messageId: string,
    approvalId: string,
    approved: boolean,
  ) => Promise<void>;
  dismissStreamError: () => void;
  clearRestoredDraft: () => void;
}

function createTempId(prefix: string): string {
  const unique =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `temp-${prefix}-${unique}`;
}

function toErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

function upsertToolCall(
  existing: ToolCall[] | undefined,
  next: ToolCall,
): ToolCall[] {
  const list = existing ?? [];
  const index = list.findIndex((item) => item.id === next.id);
  if (index === -1) {
    return [...list, next];
  }
  const updated = [...list];
  updated[index] = { ...list[index], ...next };
  return updated;
}

function appendTextBlock(
  blocks: MessageBlock[],
  kind: "thinking" | "text",
  delta: string,
): MessageBlock[] {
  if (!delta) {
    return blocks;
  }
  const last = blocks[blocks.length - 1];
  if (last && last.type === kind) {
    return [...blocks.slice(0, -1), { ...last, text: last.text + delta }];
  }
  return [...blocks, { type: kind, text: delta }];
}

function appendToolCallBlock(
  blocks: MessageBlock[],
  toolCallId: string,
): MessageBlock[] {
  if (
    blocks.some(
      (block) =>
        block.type === "tool_call" && block.tool_call_id === toolCallId,
    )
  ) {
    return blocks;
  }
  return [...blocks, { type: "tool_call", tool_call_id: toolCallId }];
}

/**
 * Manage the lifecycle of a live SSE assistant turn, including optimistic
 * message insertion, auto-create on first send, Thinking/text delta streaming,
 * MCP tool call events, inline tool approval submission, auto-title
 * propagation, pre-stream rollback, and cancellation.
 */
export function useChatStream({
  activeThreadId,
  connected,
  createNewThread,
  applyAutoTitle,
  touchThread,
  appendMessages,
  updateMessage,
  removeMessages,
  skipNextFetchFor,
  onUsageUpdated,
  onApprovalRuleSaved,
}: UseChatStreamOptions): UseChatStreamResult {
  const [isStreaming, setIsStreaming] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [streamingMessageId, setStreamingMessageId] = useState<string | null>(
    null,
  );
  const [streamError, setStreamError] = useState<string | null>(null);
  const [errorByMessageId, setErrorByMessageId] = useState<
    Record<string, string>
  >({});
  const [pendingApprovalsByToolCallId, setPendingApprovalsByToolCallId] =
    useState<Record<string, string>>({});
  const [pendingPlanApprovalByMessageId, setPendingPlanApprovalByMessageId] =
    useState<Record<string, PendingPlanApproval>>({});
  const [submittingApprovalId, setSubmittingApprovalId] = useState<
    string | null
  >(null);
  const [restoredDraft, setRestoredDraft] = useState<RestoredDraft | null>(
    null,
  );

  const abortControllerRef = useRef<AbortController | null>(null);
  const activeRunIdRef = useRef<string | null>(null);
  const streamThreadIdRef = useRef<string | null>(null);
  const stopRequestedRef = useRef(false);
  const draftTokenRef = useRef(0);
  const isMountedRef = useRef(true);

  const cancelAndAbortActiveStream = useCallback(() => {
    const runId = activeRunIdRef.current;
    const controller = abortControllerRef.current;

    if (!controller && !runId) {
      return;
    }

    stopRequestedRef.current = true;
    activeRunIdRef.current = null;
    streamThreadIdRef.current = null;
    abortControllerRef.current = null;

    if (runId) {
      // Best-effort cancel so the backend stops generating instead of waiting on disconnect.
      void cancelRun(runId).catch(() => {});
    }
    controller?.abort();

    if (isMountedRef.current) {
      setIsStreaming(false);
      setIsStopping(false);
      setStreamingMessageId(null);
      setPendingApprovalsByToolCallId({});
      setPendingPlanApprovalByMessageId({});
      setSubmittingApprovalId(null);
    }
  }, []);

  // Cancel and abort the in-flight stream whenever the user switches to a different thread.
  useEffect(() => {
    if (
      abortControllerRef.current &&
      streamThreadIdRef.current !== activeThreadId
    ) {
      cancelAndAbortActiveStream();
    }
    setStreamError(null);
  }, [activeThreadId, cancelAndAbortActiveStream]);

  // Ensure active streams are cancelled and aborted if the workspace unmounts.
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      cancelAndAbortActiveStream();
    };
  }, [cancelAndAbortActiveStream]);

  const stopStream = useCallback(async () => {
    if (!abortControllerRef.current) {
      return;
    }
    stopRequestedRef.current = true;
    setIsStopping(true);

    const runId = activeRunIdRef.current;
    if (!runId) {
      // Meta hasn't arrived yet; sendMessage will issue cancel as soon as it does.
      return;
    }

    try {
      await cancelRun(runId);
    } catch {
      // Stream may have already completed concurrently (404); ignore quietly.
    }
  }, []);

  const approveToolCall = useCallback(
    async (
      toolCallId: string,
      approvalId: string,
      decision: ToolApprovalDecision,
    ) => {
      setSubmittingApprovalId(approvalId);
      setStreamError(null);
      try {
        await submitToolApproval(approvalId, decision);
        if (decision === "always") {
          onApprovalRuleSaved?.();
        }
        setPendingApprovalsByToolCallId((prev) => {
          if (!(toolCallId in prev)) {
            return prev;
          }
          const next = { ...prev };
          delete next[toolCallId];
          return next;
        });
      } catch (err) {
        setStreamError(
          toErrorMessage(err, "Unable to submit tool approval decision."),
        );
      } finally {
        if (isMountedRef.current) {
          setSubmittingApprovalId(null);
        }
      }
    },
    [onApprovalRuleSaved],
  );

  const respondToPlanApproval = useCallback(
    async (messageId: string, approvalId: string, approved: boolean) => {
      setSubmittingApprovalId(approvalId);
      setStreamError(null);
      try {
        await submitToolApproval(approvalId, approved ? "allow_once" : "deny");
        setPendingPlanApprovalByMessageId((prev) => {
          if (!(messageId in prev)) {
            return prev;
          }
          const next = { ...prev };
          delete next[messageId];
          return next;
        });
      } catch (err) {
        setStreamError(
          toErrorMessage(err, "Unable to submit research plan decision."),
        );
      } finally {
        if (isMountedRef.current) {
          setSubmittingApprovalId(null);
        }
      }
    },
    [],
  );

  const sendMessage = useCallback(
    async (rawContent: string, mode: ChatMode = "chat"): Promise<boolean> => {
      const content = rawContent.trim();
      if (!content || !connected || abortControllerRef.current) {
        return false;
      }

      setStreamError(null);
      setPendingApprovalsByToolCallId({});
      setPendingPlanApprovalByMessageId({});
      stopRequestedRef.current = false;

      let targetThreadId = activeThreadId;
      if (!targetThreadId) {
        const created = await createNewThread({
          onBeforeSelect: (thread) => {
            // Set refs synchronously before activeThreadId changes so effects
            // neither re-fetch messages nor abort this brand-new stream.
            streamThreadIdRef.current = thread.id;
            skipNextFetchFor(thread.id);
          },
        });
        if (!created) {
          draftTokenRef.current += 1;
          setRestoredDraft({ token: draftTokenRef.current, text: rawContent });
          return false;
        }
        targetThreadId = created.id;
      } else {
        streamThreadIdRef.current = targetThreadId;
      }

      const now = new Date().toISOString();
      let userMsgId = createTempId("user");
      let assistantMsgId = createTempId("assistant");
      let metaReceived = false;
      let sawErrorEvent = false;

      const optimisticUser: Message = {
        id: userMsgId,
        thread_id: targetThreadId,
        role: "user",
        blocks: [{ type: "text", text: content }],
        status: "complete",
        model: null,
        input_tokens: null,
        output_tokens: null,
        thinking_tokens: null,
        estimated_cost_usd: null,
        tool_calls: [],
        created_at: now,
      };

      const optimisticAssistant: Message = {
        id: assistantMsgId,
        thread_id: targetThreadId,
        role: "assistant",
        blocks: [],
        status: "streaming",
        model: null,
        input_tokens: null,
        output_tokens: null,
        thinking_tokens: null,
        estimated_cost_usd: null,
        tool_calls: [],
        created_at: now,
      };

      const controller = new AbortController();
      abortControllerRef.current = controller;
      activeRunIdRef.current = null;

      appendMessages([optimisticUser, optimisticAssistant]);
      touchThread(targetThreadId);
      setIsStreaming(true);
      setIsStopping(false);
      setStreamingMessageId(assistantMsgId);

      try {
        await streamThreadMessage(targetThreadId, content, {
          mode,
          signal: controller.signal,
          onEvent: (event) => {
            if (controller.signal.aborted) {
              return;
            }

            switch (event.event) {
              case "meta": {
                metaReceived = true;
                activeRunIdRef.current = event.data.run_id;

                const prevUserId = userMsgId;
                const prevAssistantId = assistantMsgId;
                userMsgId = event.data.user_message_id;
                assistantMsgId = event.data.assistant_message_id;

                updateMessage(prevUserId, (msg) => ({
                  ...msg,
                  id: userMsgId,
                }));
                updateMessage(prevAssistantId, (msg) => ({
                  ...msg,
                  id: assistantMsgId,
                  model: event.data.model,
                }));
                setStreamingMessageId(assistantMsgId);

                if (stopRequestedRef.current) {
                  void cancelRun(event.data.run_id).catch(() => {});
                }
                break;
              }
              case "title": {
                applyAutoTitle(event.data.thread_id, event.data.title);
                break;
              }
              case "thinking_delta": {
                const targetId = assistantMsgId;
                updateMessage(targetId, (msg) => ({
                  ...msg,
                  blocks: appendTextBlock(
                    msg.blocks,
                    "thinking",
                    event.data.delta,
                  ),
                }));
                break;
              }
              case "text_delta": {
                const targetId = assistantMsgId;
                updateMessage(targetId, (msg) => ({
                  ...msg,
                  blocks: appendTextBlock(msg.blocks, "text", event.data.delta),
                }));
                break;
              }
              case "tool_approval_required": {
                const data = event.data;
                const toolCall: ToolCall = {
                  id: data.tool_call_id,
                  message_id: data.message_id,
                  mcp_server_id: data.mcp_server_id,
                  server_name: data.server_name,
                  tool_name: data.tool_name,
                  arguments: data.arguments,
                  status: "pending_approval",
                  result: null,
                  error_detail: null,
                  created_at: new Date().toISOString(),
                  completed_at: null,
                };
                updateMessage(data.message_id, (msg) => ({
                  ...msg,
                  blocks: appendToolCallBlock(msg.blocks, data.tool_call_id),
                  tool_calls: upsertToolCall(msg.tool_calls, toolCall),
                }));
                setPendingApprovalsByToolCallId((prev) => ({
                  ...prev,
                  [data.tool_call_id]: data.approval_id,
                }));
                break;
              }
              case "tool_call_started": {
                const data = event.data;
                const toolCall: ToolCall = {
                  id: data.tool_call_id,
                  message_id: data.message_id,
                  mcp_server_id: null,
                  server_name: data.server_name,
                  tool_name: data.tool_name,
                  arguments: data.arguments,
                  status: "running",
                  result: null,
                  error_detail: null,
                  created_at: new Date().toISOString(),
                  completed_at: null,
                };
                updateMessage(data.message_id, (msg) => ({
                  ...msg,
                  blocks: appendToolCallBlock(msg.blocks, data.tool_call_id),
                  tool_calls: upsertToolCall(msg.tool_calls, toolCall),
                }));
                setPendingApprovalsByToolCallId((prev) => {
                  if (!(data.tool_call_id in prev)) {
                    return prev;
                  }
                  const next = { ...prev };
                  delete next[data.tool_call_id];
                  return next;
                });
                break;
              }
              case "tool_call_completed": {
                const data = event.data;
                updateMessage(data.message_id, (msg) => ({
                  ...msg,
                  tool_calls: (msg.tool_calls ?? []).map((item) =>
                    item.id === data.tool_call_id
                      ? {
                          ...item,
                          status: data.status,
                          result: data.result,
                          error_detail: data.error_detail,
                          completed_at: new Date().toISOString(),
                        }
                      : item,
                  ),
                }));
                setPendingApprovalsByToolCallId((prev) => {
                  if (!(data.tool_call_id in prev)) {
                    return prev;
                  }
                  const next = { ...prev };
                  delete next[data.tool_call_id];
                  return next;
                });
                break;
              }
              case "usage": {
                const targetId = assistantMsgId;
                updateMessage(targetId, (msg) => ({
                  ...msg,
                  input_tokens: event.data.input_tokens,
                  output_tokens: event.data.output_tokens,
                  thinking_tokens: event.data.thinking_tokens,
                  estimated_cost_usd: event.data.estimated_cost_usd,
                }));
                onUsageUpdated?.();
                break;
              }
              case "research_plan_approval": {
                const data = event.data;
                setPendingPlanApprovalByMessageId((prev) => ({
                  ...prev,
                  [data.message_id]: {
                    approvalId: data.approval_id,
                    plan: data.plan,
                  },
                }));
                break;
              }
              case "research_plan_resolved": {
                const data = event.data;
                setPendingPlanApprovalByMessageId((prev) => {
                  if (!(data.message_id in prev)) {
                    return prev;
                  }
                  const next = { ...prev };
                  delete next[data.message_id];
                  return next;
                });
                break;
              }
              case "done": {
                const targetId = assistantMsgId;
                updateMessage(targetId, (msg) => ({
                  ...msg,
                  status: event.data.status,
                }));
                onUsageUpdated?.();
                break;
              }
              case "error": {
                sawErrorEvent = true;
                const targetId = assistantMsgId;
                updateMessage(targetId, (msg) => ({
                  ...msg,
                  status: "error",
                }));
                setErrorByMessageId((prev) => ({
                  ...prev,
                  [targetId]: event.data.detail,
                }));
                setStreamError(event.data.detail);
                break;
              }
            }
          },
        });
        return true;
      } catch (err) {
        if (controller.signal.aborted) {
          return false;
        }

        const detail = toErrorMessage(err, "Failed to generate response.");
        if (!metaReceived) {
          // Pre-stream failure (e.g., 503 missing API key): roll back draft rows and restore input.
          removeMessages([userMsgId, assistantMsgId]);
          draftTokenRef.current += 1;
          setRestoredDraft({ token: draftTokenRef.current, text: rawContent });
        } else if (!sawErrorEvent) {
          updateMessage(assistantMsgId, (msg) => ({
            ...msg,
            status: "error",
          }));
          setErrorByMessageId((prev) => ({
            ...prev,
            [assistantMsgId]: detail,
          }));
        }
        setStreamError(detail);
        return false;
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
          activeRunIdRef.current = null;
          streamThreadIdRef.current = null;
          stopRequestedRef.current = false;
        }
        if (isMountedRef.current && !controller.signal.aborted) {
          setIsStreaming(false);
          setIsStopping(false);
          setStreamingMessageId(null);
          setPendingApprovalsByToolCallId({});
          setSubmittingApprovalId(null);
        }
      }
    },
    [
      activeThreadId,
      connected,
      createNewThread,
      skipNextFetchFor,
      appendMessages,
      touchThread,
      updateMessage,
      applyAutoTitle,
      removeMessages,
      onUsageUpdated,
    ],
  );

  const dismissStreamError = useCallback(() => {
    setStreamError(null);
  }, []);

  const clearRestoredDraft = useCallback(() => {
    setRestoredDraft(null);
  }, []);

  return {
    isStreaming,
    isStopping,
    streamingMessageId,
    streamError,
    errorByMessageId,
    pendingApprovalsByToolCallId,
    pendingPlanApprovalByMessageId,
    submittingApprovalId,
    restoredDraft,
    sendMessage,
    stopStream,
    approveToolCall,
    respondToPlanApproval,
    dismissStreamError,
    clearRestoredDraft,
  };
}
