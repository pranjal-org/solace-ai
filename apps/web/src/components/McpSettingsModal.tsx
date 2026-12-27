import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  LogIn,
  Pencil,
  Plug,
  PlugZap,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import type {
  McpAuthType,
  McpServer,
  McpServerCreateRequest,
  McpServerUpdateRequest,
  McpToolInfo,
  McpTransport,
  ToolApprovalRule,
} from "../lib/api";

interface McpSettingsModalProps {
  open: boolean;
  onClose: () => void;
  mcpStdioEnabled: boolean;
  oauthCallbackUrl: string;
  servers: McpServer[];
  rules: ToolApprovalRule[];
  toolsByServerId: Record<string, McpToolInfo[]>;
  loading: boolean;
  busyServerId: string | null;
  error: string | null;
  popupBlockedUrl: string | null;
  onAddServer: (request: McpServerCreateRequest) => Promise<McpServer | null>;
  onEditServer: (
    mcpServerId: string,
    request: McpServerUpdateRequest,
  ) => Promise<McpServer | null>;
  onRemoveServer: (mcpServerId: string) => Promise<boolean>;
  onConnectServer: (mcpServerId: string) => Promise<boolean>;
  onDisconnectServer: (mcpServerId: string) => Promise<boolean>;
  onStartOAuthSignIn: (mcpServerId: string) => Promise<boolean>;
  onLoadServerTools: (mcpServerId: string) => Promise<McpToolInfo[]>;
  onRevokeRule: (ruleId: string) => Promise<boolean>;
  onDismissError: () => void;
  onDismissPopupBlockedUrl: () => void;
}

interface EnvEntry {
  key: string;
  value: string;
}

const INPUT_CLASS =
  "w-full rounded-[10px] bg-white px-3 py-1.5 text-[12.5px] text-[#1D1D1F] placeholder:text-[#86868B] ring-1 ring-black/[0.10] transition focus:outline-none focus:ring-[3px] focus:ring-[#007AFF]/20";

/**
 * macOS System Settings–styled modal for configuring local `stdio` or remote
 * HTTP MCP servers, viewing discovered tools, and revoking saved permissions.
 */
export function McpSettingsModal({
  open,
  onClose,
  mcpStdioEnabled,
  oauthCallbackUrl,
  servers,
  rules,
  toolsByServerId,
  loading,
  busyServerId,
  error,
  popupBlockedUrl,
  onAddServer,
  onEditServer,
  onRemoveServer,
  onConnectServer,
  onDisconnectServer,
  onStartOAuthSignIn,
  onLoadServerTools,
  onRevokeRule,
  onDismissError,
  onDismissPopupBlockedUrl,
}: McpSettingsModalProps) {
  const [tab, setTab] = useState<"servers" | "permissions">("servers");
  const [showForm, setShowForm] = useState(false);
  const [editingServer, setEditingServer] = useState<McpServer | null>(null);
  const [expandedToolsId, setExpandedToolsId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [showOAuthAdvanced, setShowOAuthAdvanced] = useState(false);
  const [copiedCallback, setCopiedCallback] = useState(false);

  const [transport, setTransport] = useState<McpTransport>(() =>
    mcpStdioEnabled ? "stdio" : "streamable_http",
  );
  const [authType, setAuthType] = useState<McpAuthType>("none");
  const [name, setName] = useState("");
  const [command, setCommand] = useState("");
  const [argsText, setArgsText] = useState("");
  const [url, setUrl] = useState("");
  const [envRows, setEnvRows] = useState<EnvEntry[]>([]);
  const [headerRows, setHeaderRows] = useState<EnvEntry[]>([]);
  const [oauthScope, setOauthScope] = useState("");
  const [oauthClientId, setOauthClientId] = useState("");
  const [oauthClientSecret, setOauthClientSecret] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const resetForm = () => {
    setShowForm(false);
    setEditingServer(null);
    setTransport(mcpStdioEnabled ? "stdio" : "streamable_http");
    setAuthType("none");
    setName("");
    setCommand("");
    setArgsText("");
    setUrl("");
    setEnvRows([]);
    setHeaderRows([]);
    setOauthScope("");
    setOauthClientId("");
    setOauthClientSecret("");
    setShowOAuthAdvanced(false);
    setEnabled(true);
  };

  const openAddForm = () => {
    resetForm();
    setShowForm(true);
  };

  const openEditForm = (server: McpServer) => {
    setEditingServer(server);
    setTransport(server.transport);
    setAuthType(server.auth_type);
    setName(server.name);
    setCommand(server.command ?? "");
    setArgsText(server.args.join("\n"));
    setUrl(server.url ?? "");
    // Secret values are never returned from backend; keep blank unless user enters replacements.
    setEnvRows([]);
    setHeaderRows([]);
    setOauthScope(server.oauth_scope ?? "");
    setOauthClientId(server.oauth_client_id ?? "");
    setOauthClientSecret("");
    setShowOAuthAdvanced(
      Boolean(
        server.oauth_scope ||
          server.oauth_client_id ||
          server.oauth_has_client_secret,
      ),
    );
    setEnabled(server.enabled);
    setShowForm(true);
  };

  const handleCopyCallbackUrl = async () => {
    try {
      await navigator.clipboard.writeText(oauthCallbackUrl);
      setCopiedCallback(true);
      window.setTimeout(() => setCopiedCallback(false), 1800);
    } catch {
      // Clipboard API may be unavailable in insecure contexts.
    }
  };

  const buildKvDict = (rows: EnvEntry[]): Record<string, string> => {
    const dict: Record<string, string> = {};
    for (const row of rows) {
      const key = row.key.trim();
      if (key) {
        dict[key] = row.value;
      }
    }
    return dict;
  };

  const handleSubmitForm = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      return;
    }
    if (transport === "stdio" && !command.trim()) {
      return;
    }
    if (transport === "streamable_http" && !url.trim()) {
      return;
    }

    const args = argsText
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.length > 0);
    const envDict = buildKvDict(envRows);
    const headerDict = buildKvDict(headerRows);

    setSubmitting(true);
    try {
      if (editingServer) {
        const updatePayload: McpServerUpdateRequest =
          transport === "stdio"
            ? {
                name: name.trim(),
                command: command.trim(),
                args,
                enabled,
                ...(Object.keys(envDict).length > 0 ? { env: envDict } : {}),
              }
            : {
                name: name.trim(),
                url: url.trim(),
                auth_type: authType,
                enabled,
                ...(authType === "oauth"
                  ? {
                      oauth_scope: oauthScope.trim() || null,
                      oauth_client_id: oauthClientId.trim() || null,
                      ...(oauthClientSecret.trim()
                        ? { oauth_client_secret: oauthClientSecret.trim() }
                        : {}),
                    }
                  : Object.keys(headerDict).length > 0
                    ? { headers: headerDict }
                    : {}),
              };
        const updated = await onEditServer(editingServer.id, updatePayload);
        if (updated) {
          resetForm();
        }
      } else {
        const createPayload: McpServerCreateRequest =
          transport === "stdio"
            ? {
                name: name.trim(),
                transport: "stdio",
                command: command.trim(),
                args,
                env: envDict,
                enabled,
              }
            : {
                name: name.trim(),
                transport: "streamable_http",
                url: url.trim(),
                auth_type: authType,
                enabled,
                ...(authType === "oauth"
                  ? {
                      oauth_scope: oauthScope.trim() || null,
                      oauth_client_id: oauthClientId.trim() || null,
                      oauth_client_secret: oauthClientSecret.trim() || null,
                    }
                  : { headers: headerDict }),
              };
        const created = await onAddServer(createPayload);
        if (created) {
          resetForm();
        }
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleTools = async (server: McpServer) => {
    if (expandedToolsId === server.id) {
      setExpandedToolsId(null);
      return;
    }
    setExpandedToolsId(server.id);
    if (server.status === "connected" && !toolsByServerId[server.id]) {
      await onLoadServerTools(server.id);
    }
  };

  const statusDotClass = (status: McpServer["status"]) => {
    if (status === "connected") return "bg-[#34C759]";
    if (status === "error") return "bg-[#FF3B30]";
    if (status === "connecting") return "bg-[#FF9500] animate-pulse";
    return "bg-[#C7C7CC]";
  };

  const renderOAuthBadge = (server: McpServer) => {
    if (server.auth_type !== "oauth") return null;
    if (server.oauth_status === "pending") {
      return (
        <span className="rounded-md bg-[#FFF4E5] px-1.5 py-0.5 text-[10px] font-medium text-[#B25E09] ring-1 ring-[#FF9500]/20 animate-pulse">
          Awaiting sign-in…
        </span>
      );
    }
    if (server.oauth_status === "authorized") {
      return (
        <span className="rounded-md bg-[#EAF8EE] px-1.5 py-0.5 text-[10px] font-medium text-[#1F7A38] ring-1 ring-[#34C759]/20">
          Authorized
        </span>
      );
    }
    if (server.oauth_status === "expired") {
      return (
        <span className="rounded-md bg-[#FFF4E5] px-1.5 py-0.5 text-[10px] font-medium text-[#B25E09] ring-1 ring-[#FF9500]/20">
          Token expired
        </span>
      );
    }
    return (
      <span className="rounded-md bg-black/[0.04] px-1.5 py-0.5 text-[10px] font-medium text-[#6E6E73]">
        Sign-in required
      </span>
    );
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/25 p-4 backdrop-blur-[6px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="MCP Tools & Permissions"
        className="animate-modal-in flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-[20px] bg-white shadow-[0_24px_64px_rgba(0,0,0,0.18),0_0_0_1px_rgba(0,0,0,0.06)]"
      >
        <div className="flex items-start justify-between border-b border-black/[0.06] px-6 py-4">
          <div>
            <h2 className="font-display text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
              Tools &amp; MCP
            </h2>
            <p className="mt-0.5 text-[12px] text-[#6E6E73]">
              Manage local stdio or remote HTTP MCP servers and saved approvals.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close MCP settings"
            className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[#F5F5F7] text-[#6E6E73] transition hover:bg-[#E8E8ED] hover:text-[#1D1D1F]"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <div className="border-b border-black/[0.06] bg-[#FAFAFC] px-6 py-2.5">
          <div className="inline-flex rounded-[10px] bg-black/[0.05] p-0.5">
            <button
              type="button"
              onClick={() => setTab("servers")}
              className={`rounded-[8px] px-3.5 py-1 text-[12px] font-medium transition ${
                tab === "servers"
                  ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                  : "text-[#6E6E73] hover:text-[#1D1D1F]"
              }`}
            >
              Servers ({servers.length})
            </button>
            <button
              type="button"
              onClick={() => setTab("permissions")}
              className={`rounded-[8px] px-3.5 py-1 text-[12px] font-medium transition ${
                tab === "permissions"
                  ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                  : "text-[#6E6E73] hover:text-[#1D1D1F]"
              }`}
            >
              Permissions ({rules.length})
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-6">
          {error && (
            <div
              role="alert"
              className="mb-4 flex items-start justify-between gap-2 rounded-xl bg-[#FFEBEA] px-3.5 py-2.5 text-xs text-[#C0261D] ring-1 ring-[#FF3B30]/15"
            >
              <div className="flex items-start gap-2">
                <AlertCircle
                  className="mt-0.5 h-3.5 w-3.5 shrink-0"
                  aria-hidden="true"
                />
                <span>{error}</span>
              </div>
              <button
                type="button"
                onClick={onDismissError}
                aria-label="Dismiss error"
                className="rounded-md p-0.5 hover:bg-[#FF3B30]/10"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          )}

          {popupBlockedUrl && (
            <div className="mb-4 flex items-start justify-between gap-2 rounded-xl bg-[#EEF5FF] px-3.5 py-2.5 text-xs text-[#0051B3] ring-1 ring-[#007AFF]/15">
              <div className="flex flex-wrap items-center gap-1.5">
                <span>Your browser blocked the sign-in popup.</span>
                <a
                  href={popupBlockedUrl}
                  target="_blank"
                  rel="noreferrer"
                  onClick={onDismissPopupBlockedUrl}
                  className="inline-flex items-center gap-1 font-semibold underline hover:text-[#003D86]"
                >
                  Open sign-in page
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              </div>
              <button
                type="button"
                onClick={onDismissPopupBlockedUrl}
                aria-label="Dismiss popup notice"
                className="rounded-md p-0.5 hover:bg-[#007AFF]/10"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          )}

          {tab === "servers" ? (
            <div className="space-y-4">
              {!showForm && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={openAddForm}
                    className="inline-flex items-center gap-1.5 rounded-full bg-[#007AFF] px-3.5 py-1.5 text-[12px] font-medium text-white shadow-xs transition hover:bg-[#0066D6]"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    Add server
                  </button>
                </div>
              )}

              {showForm && (
                <form
                  onSubmit={(event) => void handleSubmitForm(event)}
                  className="space-y-3.5 rounded-2xl bg-[#F5F5F7] p-4 text-xs ring-1 ring-black/[0.05]"
                >
                  <div className="flex items-center justify-between">
                    <h3 className="text-[13px] font-semibold text-[#1D1D1F]">
                      {editingServer
                        ? `Edit "${editingServer.name}"`
                        : "Add MCP server"}
                    </h3>
                    <button
                      type="button"
                      onClick={resetForm}
                      className="text-[12px] font-medium text-[#6E6E73] hover:text-[#1D1D1F]"
                    >
                      Cancel
                    </button>
                  </div>

                  {!editingServer && (
                    <div>
                      <span className="mb-1.5 block font-medium text-[#1D1D1F]">
                        Transport
                      </span>
                      <div className="inline-flex rounded-[10px] bg-black/[0.06] p-0.5">
                        {mcpStdioEnabled && (
                          <button
                            type="button"
                            onClick={() => setTransport("stdio")}
                            className={`rounded-[8px] px-3 py-1 text-[12px] font-medium transition ${
                              transport === "stdio"
                                ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                                : "text-[#6E6E73] hover:text-[#1D1D1F]"
                            }`}
                          >
                            Local (stdio)
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => setTransport("streamable_http")}
                          className={`rounded-[8px] px-3 py-1 text-[12px] font-medium transition ${
                            transport === "streamable_http"
                              ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                              : "text-[#6E6E73] hover:text-[#1D1D1F]"
                          }`}
                        >
                          Remote (HTTP)
                        </button>
                      </div>
                    </div>
                  )}

                  {transport === "stdio" ? (
                    <>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <label className="block">
                          <span className="mb-1 block font-medium text-[#1D1D1F]">
                            Name
                          </span>
                          <input
                            type="text"
                            required
                            maxLength={50}
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            placeholder="Local Notes"
                            className={INPUT_CLASS}
                          />
                        </label>

                        <label className="block">
                          <span className="mb-1 block font-medium text-[#1D1D1F]">
                            Command
                          </span>
                          <input
                            type="text"
                            required
                            value={command}
                            onChange={(e) => setCommand(e.target.value)}
                            placeholder="npx"
                            className={`${INPUT_CLASS} font-mono`}
                          />
                        </label>
                      </div>

                      <label className="block">
                        <span className="mb-1 block font-medium text-[#1D1D1F]">
                          Arguments (one per line)
                        </span>
                        <textarea
                          rows={3}
                          value={argsText}
                          onChange={(e) => setArgsText(e.target.value)}
                          placeholder={"-y\n@modelcontextprotocol/server-filesystem\n/Users/me/notes"}
                          className={`${INPUT_CLASS} font-mono`}
                        />
                      </label>

                      <div>
                        <div className="mb-1.5 flex items-center justify-between">
                          <span className="font-medium text-[#1D1D1F]">
                            Environment variables
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setEnvRows((prev) => [
                                ...prev,
                                { key: "", value: "" },
                              ])
                            }
                            className="text-[11.5px] font-medium text-[#007AFF] hover:text-[#0066D6]"
                          >
                            + Add variable
                          </button>
                        </div>
                        {editingServer && editingServer.env_keys.length > 0 && (
                          <p className="mb-1.5 text-[11px] text-[#6E6E73]">
                            Saved keys:{" "}
                            <span className="font-mono text-[#1D1D1F]">
                              {editingServer.env_keys.join(", ")}
                            </span>
                            . Leave empty to keep existing secrets.
                          </p>
                        )}
                        <div className="space-y-1.5">
                          {envRows.map((row, idx) => (
                            <div key={idx} className="flex items-center gap-2">
                              <input
                                type="text"
                                value={row.key}
                                onChange={(e) =>
                                  setEnvRows((prev) =>
                                    prev.map((item, i) =>
                                      i === idx
                                        ? { ...item, key: e.target.value }
                                        : item,
                                    ),
                                  )
                                }
                                placeholder="KEY"
                                className="w-2/5 rounded-[10px] bg-white px-2.5 py-1.5 font-mono text-[11.5px] ring-1 ring-black/[0.10] focus:outline-none focus:ring-[3px] focus:ring-[#007AFF]/20"
                              />
                              <input
                                type="password"
                                value={row.value}
                                onChange={(e) =>
                                  setEnvRows((prev) =>
                                    prev.map((item, i) =>
                                      i === idx
                                        ? { ...item, value: e.target.value }
                                        : item,
                                    ),
                                  )
                                }
                                placeholder="value"
                                className="flex-1 rounded-[10px] bg-white px-2.5 py-1.5 font-mono text-[11.5px] ring-1 ring-black/[0.10] focus:outline-none focus:ring-[3px] focus:ring-[#007AFF]/20"
                              />
                              <button
                                type="button"
                                onClick={() =>
                                  setEnvRows((prev) =>
                                    prev.filter((_, i) => i !== idx),
                                  )
                                }
                                aria-label="Remove variable"
                                className="rounded-lg p-1 text-[#86868B] hover:bg-black/[0.06] hover:text-[#1D1D1F]"
                              >
                                <X className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          ))}
                        </div>
                      </div>
                    </>
                  ) : (
                    <>
                      <label className="block">
                        <span className="mb-1 block font-medium text-[#1D1D1F]">
                          Name
                        </span>
                        <input
                          type="text"
                          required
                          maxLength={50}
                          value={name}
                          onChange={(e) => setName(e.target.value)}
                          placeholder="GitHub Remote"
                          className={INPUT_CLASS}
                        />
                      </label>

                      <label className="block">
                        <span className="mb-1 block font-medium text-[#1D1D1F]">
                          Server URL (Streamable HTTP)
                        </span>
                        <input
                          type="url"
                          required
                          value={url}
                          onChange={(e) => setUrl(e.target.value)}
                          placeholder="https://api.githubcopilot.com/mcp/"
                          className={`${INPUT_CLASS} font-mono`}
                        />
                      </label>

                      <div>
                        <span className="mb-1.5 block font-medium text-[#1D1D1F]">
                          Authentication
                        </span>
                        <div className="inline-flex rounded-[10px] bg-black/[0.06] p-0.5">
                          <button
                            type="button"
                            onClick={() => setAuthType("none")}
                            className={`rounded-[8px] px-3 py-1 text-[12px] font-medium transition ${
                              authType === "none"
                                ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                                : "text-[#6E6E73] hover:text-[#1D1D1F]"
                            }`}
                          >
                            None / Headers
                          </button>
                          <button
                            type="button"
                            onClick={() => setAuthType("oauth")}
                            className={`rounded-[8px] px-3 py-1 text-[12px] font-medium transition ${
                              authType === "oauth"
                                ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                                : "text-[#6E6E73] hover:text-[#1D1D1F]"
                            }`}
                          >
                            OAuth 2.1
                          </button>
                        </div>
                      </div>

                      {authType === "oauth" ? (
                        <div className="space-y-3 rounded-xl bg-white/80 p-3 ring-1 ring-black/[0.06]">
                          <p className="text-[11.5px] leading-relaxed text-[#6E6E73]">
                            Uses PKCE (<code className="font-mono">S256</code>)
                            and automatic client registration where supported.
                            Save this server, then click{" "}
                            <span className="font-medium text-[#1D1D1F]">
                              Sign in
                            </span>
                            .
                          </p>

                          <div>
                            <span className="mb-1 block text-[11px] font-medium text-[#6E6E73]">
                              Callback URL
                            </span>
                            <div className="flex items-center gap-1.5">
                              <input
                                type="text"
                                readOnly
                                value={oauthCallbackUrl}
                                className="flex-1 rounded-[10px] bg-[#F5F5F7] px-2.5 py-1.5 font-mono text-[11px] text-[#1D1D1F] ring-1 ring-black/[0.06] focus:outline-none"
                              />
                              <button
                                type="button"
                                onClick={() => void handleCopyCallbackUrl()}
                                className="inline-flex shrink-0 items-center gap-1 rounded-[10px] bg-white px-2.5 py-1.5 text-[11px] font-medium text-[#1D1D1F] ring-1 ring-black/[0.10] transition hover:bg-[#F5F5F7]"
                              >
                                {copiedCallback ? (
                                  <>
                                    <Check
                                      className="h-3 w-3 text-[#34C759]"
                                      aria-hidden="true"
                                    />
                                    Copied
                                  </>
                                ) : (
                                  <>
                                    <Copy
                                      className="h-3 w-3"
                                      aria-hidden="true"
                                    />
                                    Copy
                                  </>
                                )}
                              </button>
                            </div>
                          </div>

                          <div>
                            <button
                              type="button"
                              onClick={() =>
                                setShowOAuthAdvanced((prev) => !prev)
                              }
                              className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[#6E6E73] transition hover:text-[#1D1D1F]"
                            >
                              {showOAuthAdvanced ? (
                                <ChevronDown
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                              ) : (
                                <ChevronRight
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                              )}
                              Advanced (optional pre-registered client)
                            </button>

                            {showOAuthAdvanced && (
                              <div className="mt-2.5 space-y-2.5">
                                <label className="block">
                                  <span className="mb-1 block text-[11px] font-medium text-[#1D1D1F]">
                                    Scopes (space-separated)
                                  </span>
                                  <input
                                    type="text"
                                    value={oauthScope}
                                    onChange={(e) =>
                                      setOauthScope(e.target.value)
                                    }
                                    placeholder="read:user repo"
                                    className={`${INPUT_CLASS} font-mono`}
                                  />
                                </label>
                                <div className="grid gap-2.5 sm:grid-cols-2">
                                  <label className="block">
                                    <span className="mb-1 block text-[11px] font-medium text-[#1D1D1F]">
                                      Client ID
                                    </span>
                                    <input
                                      type="text"
                                      value={oauthClientId}
                                      onChange={(e) =>
                                        setOauthClientId(e.target.value)
                                      }
                                      placeholder="Optional"
                                      className={`${INPUT_CLASS} font-mono`}
                                    />
                                  </label>
                                  <label className="block">
                                    <span className="mb-1 block text-[11px] font-medium text-[#1D1D1F]">
                                      Client Secret
                                    </span>
                                    <input
                                      type="password"
                                      value={oauthClientSecret}
                                      onChange={(e) =>
                                        setOauthClientSecret(e.target.value)
                                      }
                                      placeholder={
                                        editingServer?.oauth_has_client_secret
                                          ? "Saved — leave blank to keep"
                                          : "Optional"
                                      }
                                      className={`${INPUT_CLASS} font-mono`}
                                    />
                                  </label>
                                </div>
                              </div>
                            )}
                          </div>
                        </div>
                      ) : (
                        <div>
                          <div className="mb-1.5 flex items-center justify-between">
                            <span className="font-medium text-[#1D1D1F]">
                              HTTP headers
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setHeaderRows((prev) => [
                                  ...prev,
                                  { key: "", value: "" },
                                ])
                              }
                              className="text-[11.5px] font-medium text-[#007AFF] hover:text-[#0066D6]"
                            >
                              + Add header
                            </button>
                          </div>
                          {editingServer &&
                            editingServer.header_keys.length > 0 && (
                              <p className="mb-1.5 text-[11px] text-[#6E6E73]">
                                Saved header keys:{" "}
                                <span className="font-mono text-[#1D1D1F]">
                                  {editingServer.header_keys.join(", ")}
                                </span>
                                . Leave empty to keep existing secrets.
                              </p>
                            )}
                          <div className="space-y-1.5">
                            {headerRows.map((row, idx) => (
                              <div key={idx} className="flex items-center gap-2">
                                <input
                                  type="text"
                                  value={row.key}
                                  onChange={(e) =>
                                    setHeaderRows((prev) =>
                                      prev.map((item, i) =>
                                        i === idx
                                          ? { ...item, key: e.target.value }
                                          : item,
                                      ),
                                    )
                                  }
                                  placeholder="Authorization"
                                  className="w-2/5 rounded-[10px] bg-white px-2.5 py-1.5 font-mono text-[11.5px] ring-1 ring-black/[0.10] focus:outline-none focus:ring-[3px] focus:ring-[#007AFF]/20"
                                />
                                <input
                                  type="password"
                                  value={row.value}
                                  onChange={(e) =>
                                    setHeaderRows((prev) =>
                                      prev.map((item, i) =>
                                        i === idx
                                          ? { ...item, value: e.target.value }
                                          : item,
                                      ),
                                    )
                                  }
                                  placeholder="Bearer ..."
                                  className="flex-1 rounded-[10px] bg-white px-2.5 py-1.5 font-mono text-[11.5px] ring-1 ring-black/[0.10] focus:outline-none focus:ring-[3px] focus:ring-[#007AFF]/20"
                                />
                                <button
                                  type="button"
                                  onClick={() =>
                                    setHeaderRows((prev) =>
                                      prev.filter((_, i) => i !== idx),
                                    )
                                  }
                                  aria-label="Remove header"
                                  className="rounded-lg p-1 text-[#86868B] hover:bg-black/[0.06] hover:text-[#1D1D1F]"
                                >
                                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                                </button>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </>
                  )}

                  <div className="flex items-center justify-between pt-1">
                    <label className="inline-flex items-center gap-2 text-[12px] text-[#1D1D1F]">
                      <input
                        type="checkbox"
                        checked={enabled}
                        onChange={(e) => setEnabled(e.target.checked)}
                        className="h-3.5 w-3.5 rounded accent-[#007AFF]"
                      />
                      Enabled
                    </label>

                    <button
                      type="submit"
                      disabled={submitting}
                      className="rounded-full bg-[#007AFF] px-4 py-1.5 text-[12px] font-medium text-white shadow-xs transition hover:bg-[#0066D6] disabled:opacity-50"
                    >
                      {submitting
                        ? "Saving..."
                        : editingServer
                          ? "Save changes"
                          : "Add server"}
                    </button>
                  </div>
                </form>
              )}

              {loading && servers.length === 0 ? (
                <p className="py-10 text-center text-[13px] text-[#6E6E73]">
                  Loading MCP servers...
                </p>
              ) : servers.length === 0 ? (
                <p className="py-10 text-center text-[13px] text-[#6E6E73]">
                  No MCP servers configured yet. Add a local or remote server to
                  give Gemini tools.
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {servers.map((server) => {
                    const isBusy = busyServerId === server.id;
                    const isConnected = server.status === "connected";
                    const toolsExpanded = expandedToolsId === server.id;
                    const discoveredTools = toolsByServerId[server.id] ?? [];

                    return (
                      <li
                        key={server.id}
                        className="rounded-2xl bg-[#F5F5F7]/65 p-3.5 ring-1 ring-black/[0.06] transition hover:bg-[#F5F5F7]"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span
                                className={`h-2 w-2 shrink-0 rounded-full ${statusDotClass(server.status)}`}
                                title={server.status}
                              />
                              <span className="truncate text-[13.5px] font-medium text-[#1D1D1F]">
                                {server.name}
                              </span>
                              <span className="rounded-md bg-white px-1.5 py-0.5 font-mono text-[10px] text-[#6E6E73] ring-1 ring-black/[0.05]">
                                {server.transport}
                              </span>
                              {renderOAuthBadge(server)}
                              {!server.enabled && (
                                <span className="rounded-md bg-black/[0.05] px-1.5 py-0.5 text-[10px] text-[#6E6E73]">
                                  disabled
                                </span>
                              )}
                            </div>

                            <p className="mt-1 truncate font-mono text-[11px] text-[#6E6E73]">
                              {server.transport === "streamable_http"
                                ? server.url
                                : `${server.command ?? ""} ${server.args.join(" ")}`}
                            </p>

                            {server.transport === "stdio" &&
                              server.env_keys.length > 0 && (
                                <p className="mt-0.5 text-[11px] text-[#86868B]">
                                  Env keys:{" "}
                                  <span className="font-mono">
                                    {server.env_keys.join(", ")}
                                  </span>
                                </p>
                              )}

                            {server.transport === "streamable_http" &&
                              server.header_keys.length > 0 && (
                                <p className="mt-0.5 text-[11px] text-[#86868B]">
                                  Header keys:{" "}
                                  <span className="font-mono">
                                    {server.header_keys.join(", ")}
                                  </span>
                                </p>
                              )}

                            {server.error_detail && (
                              <p className="mt-1.5 text-[11.5px] text-[#C0261D]">
                                {server.error_detail}
                              </p>
                            )}
                          </div>

                          <div className="flex shrink-0 items-center gap-1.5">
                            {isConnected ? (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  void onDisconnectServer(server.id)
                                }
                                className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-[11.5px] font-medium text-[#1D1D1F] shadow-xs ring-1 ring-black/[0.08] transition hover:bg-[#F5F5F7] disabled:opacity-50"
                              >
                                <Plug className="h-3 w-3" aria-hidden="true" />
                                Disconnect
                              </button>
                            ) : server.auth_type === "oauth" &&
                              server.oauth_status !== "authorized" ? (
                              <button
                                type="button"
                                disabled={isBusy || !server.enabled}
                                onClick={() =>
                                  void onStartOAuthSignIn(server.id)
                                }
                                className="inline-flex items-center gap-1 rounded-full bg-[#007AFF] px-3 py-1 text-[11.5px] font-medium text-white shadow-xs transition hover:bg-[#0066D6] disabled:opacity-50"
                              >
                                <LogIn
                                  className="h-3 w-3"
                                  aria-hidden="true"
                                />
                                {isBusy ? "Starting..." : "Sign in"}
                              </button>
                            ) : (
                              <button
                                type="button"
                                disabled={isBusy || !server.enabled}
                                onClick={() => void onConnectServer(server.id)}
                                className="inline-flex items-center gap-1 rounded-full bg-[#007AFF] px-3 py-1 text-[11.5px] font-medium text-white shadow-xs transition hover:bg-[#0066D6] disabled:opacity-50"
                              >
                                <PlugZap
                                  className="h-3 w-3"
                                  aria-hidden="true"
                                />
                                {isBusy ? "Connecting..." : "Connect"}
                              </button>
                            )}

                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => openEditForm(server)}
                              aria-label={`Edit ${server.name}`}
                              className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[#6E6E73] transition hover:bg-black/[0.06] hover:text-[#1D1D1F] disabled:opacity-50"
                            >
                              <Pencil
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                            </button>

                            {confirmDeleteId === server.id ? (
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => {
                                    void onRemoveServer(server.id);
                                    setConfirmDeleteId(null);
                                  }}
                                  className="rounded-full bg-[#FF3B30] px-2.5 py-1 text-[10.5px] font-medium text-white hover:bg-[#E02E24]"
                                >
                                  Delete
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteId(null)}
                                  className="rounded-full px-2 py-1 text-[10.5px] text-[#6E6E73] hover:bg-black/[0.06]"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => setConfirmDeleteId(server.id)}
                                aria-label={`Delete ${server.name}`}
                                className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[#6E6E73] transition hover:bg-[#FFEBEA] hover:text-[#C0261D] disabled:opacity-50"
                              >
                                <Trash2
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                              </button>
                            )}
                          </div>
                        </div>

                        {isConnected && (
                          <div className="mt-2.5 border-t border-black/[0.06] pt-2.5">
                            <button
                              type="button"
                              onClick={() => void handleToggleTools(server)}
                              className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[#6E6E73] transition hover:text-[#1D1D1F]"
                            >
                              {toolsExpanded ? (
                                <ChevronDown
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                              ) : (
                                <ChevronRight
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                              )}
                              {server.tool_count}{" "}
                              {server.tool_count === 1 ? "tool" : "tools"}{" "}
                              discovered
                            </button>

                            {toolsExpanded && (
                              <ul className="mt-2 space-y-1.5">
                                {discoveredTools.map((tool) => (
                                  <li
                                    key={tool.qualified_name}
                                    className="rounded-xl bg-white px-3 py-2 text-[11.5px] ring-1 ring-black/[0.05]"
                                  >
                                    <code className="font-mono font-medium text-[#1D1D1F]">
                                      {tool.name}
                                    </code>
                                    {tool.description && (
                                      <p className="mt-0.5 text-[#6E6E73]">
                                        {tool.description}
                                      </p>
                                    )}
                                  </li>
                                ))}
                              </ul>
                            )}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          ) : rules.length === 0 ? (
            <p className="py-10 text-center text-[13px] text-[#6E6E73]">
              No always-allowed tools yet. Click &ldquo;Always allow&rdquo; on a
              tool prompt to save a rule here.
            </p>
          ) : (
            <ul className="divide-y divide-black/[0.06] overflow-hidden rounded-2xl bg-[#F5F5F7]/65 ring-1 ring-black/[0.06]">
              {rules.map((rule) => (
                <li
                  key={rule.id}
                  className="flex items-center justify-between gap-3 px-4 py-3 text-xs"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="rounded-md bg-white px-1.5 py-0.5 text-[11px] font-medium text-[#6E6E73] ring-1 ring-black/[0.05]">
                      {rule.server_name}
                    </span>
                    <code className="truncate font-mono text-[12px] text-[#1D1D1F]">
                      {rule.tool_name}
                    </code>
                  </div>
                  <button
                    type="button"
                    onClick={() => void onRevokeRule(rule.id)}
                    className="shrink-0 rounded-full bg-white px-3 py-1 text-[11.5px] font-medium text-[#C0261D] shadow-xs ring-1 ring-black/[0.06] transition hover:bg-[#FFEBEA]"
                  >
                    Revoke
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
