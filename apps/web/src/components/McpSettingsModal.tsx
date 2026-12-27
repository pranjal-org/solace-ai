import {
  AlertCircle,
  ChevronDown,
  ChevronRight,
  Pencil,
  Plug,
  PlugZap,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import type {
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
  servers: McpServer[];
  rules: ToolApprovalRule[];
  toolsByServerId: Record<string, McpToolInfo[]>;
  loading: boolean;
  busyServerId: string | null;
  error: string | null;
  onAddServer: (request: McpServerCreateRequest) => Promise<McpServer | null>;
  onEditServer: (
    mcpServerId: string,
    request: McpServerUpdateRequest,
  ) => Promise<McpServer | null>;
  onRemoveServer: (mcpServerId: string) => Promise<boolean>;
  onConnectServer: (mcpServerId: string) => Promise<boolean>;
  onDisconnectServer: (mcpServerId: string) => Promise<boolean>;
  onLoadServerTools: (mcpServerId: string) => Promise<McpToolInfo[]>;
  onRevokeRule: (ruleId: string) => Promise<boolean>;
  onDismissError: () => void;
}

interface EnvEntry {
  key: string;
  value: string;
}

/**
 * Centered settings modal for configuring local `stdio` MCP servers, viewing
 * discovered tool schemas, and revoking saved 'Always allow' permission rules.
 */
export function McpSettingsModal({
  open,
  onClose,
  mcpStdioEnabled,
  servers,
  rules,
  toolsByServerId,
  loading,
  busyServerId,
  error,
  onAddServer,
  onEditServer,
  onRemoveServer,
  onConnectServer,
  onDisconnectServer,
  onLoadServerTools,
  onRevokeRule,
  onDismissError,
}: McpSettingsModalProps) {
  const [tab, setTab] = useState<"servers" | "permissions">("servers");
  const [showForm, setShowForm] = useState(false);
  const [editingServer, setEditingServer] = useState<McpServer | null>(null);
  const [expandedToolsId, setExpandedToolsId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [transport, setTransport] = useState<McpTransport>(() =>
    mcpStdioEnabled ? "stdio" : "streamable_http",
  );
  const [name, setName] = useState("");
  const [command, setCommand] = useState("");
  const [argsText, setArgsText] = useState("");
  const [url, setUrl] = useState("");
  const [envRows, setEnvRows] = useState<EnvEntry[]>([]);
  const [headerRows, setHeaderRows] = useState<EnvEntry[]>([]);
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
    setName("");
    setCommand("");
    setArgsText("");
    setUrl("");
    setEnvRows([]);
    setHeaderRows([]);
    setEnabled(true);
  };

  const openAddForm = () => {
    resetForm();
    setShowForm(true);
  };

  const openEditForm = (server: McpServer) => {
    setEditingServer(server);
    setTransport(server.transport);
    setName(server.name);
    setCommand(server.command ?? "");
    setArgsText(server.args.join("\n"));
    setUrl(server.url ?? "");
    // Secret values are never returned from backend; keep blank unless user enters replacements.
    setEnvRows([]);
    setHeaderRows([]);
    setEnabled(server.enabled);
    setShowForm(true);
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
                enabled,
                ...(Object.keys(headerDict).length > 0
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
                headers: headerDict,
                enabled,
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
    if (status === "connected") return "bg-emerald-500";
    if (status === "error") return "bg-rose-500";
    if (status === "connecting") return "bg-amber-400 animate-pulse";
    return "bg-stone-300";
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-stone-900/40 p-4 backdrop-blur-[1px]"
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
        className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-xl"
      >
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-stone-900">
              MCP Tools &amp; Permissions
            </h2>
            <p className="text-xs text-stone-500">
              Manage local stdio or remote HTTP MCP servers and saved tool approvals.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close MCP settings"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-stone-500 hover:bg-stone-100 hover:text-stone-900"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex items-center gap-1 border-b border-stone-200 bg-stone-50 px-5 pt-2">
          <button
            type="button"
            onClick={() => setTab("servers")}
            className={`rounded-t-lg px-3 py-1.5 text-xs font-medium transition ${
              tab === "servers"
                ? "border border-b-white border-stone-200 bg-white text-stone-900 -mb-px"
                : "text-stone-500 hover:text-stone-800"
            }`}
          >
            Servers ({servers.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("permissions")}
            className={`rounded-t-lg px-3 py-1.5 text-xs font-medium transition ${
              tab === "permissions"
                ? "border border-b-white border-stone-200 bg-white text-stone-900 -mb-px"
                : "text-stone-500 hover:text-stone-800"
            }`}
          >
            Permissions ({rules.length})
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {error && (
            <div
              role="alert"
              className="mb-4 flex items-start justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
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
                className="rounded p-0.5 hover:bg-rose-100"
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
                    className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-stone-700"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    Add server
                  </button>
                </div>
              )}

              {showForm && (
                <form
                  onSubmit={(event) => void handleSubmitForm(event)}
                  className="space-y-3 rounded-xl border border-stone-200 bg-stone-50 p-4 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold text-stone-900">
                      {editingServer ? `Edit "${editingServer.name}"` : "Add MCP server"}
                    </h3>
                    <button
                      type="button"
                      onClick={resetForm}
                      className="text-stone-500 hover:text-stone-800"
                    >
                      Cancel
                    </button>
                  </div>

                  {!editingServer && (
                    <div>
                      <span className="mb-1 block font-medium text-stone-700">
                        Transport
                      </span>
                      <div className="inline-flex rounded-lg border border-stone-200 bg-white p-0.5">
                        {mcpStdioEnabled && (
                          <button
                            type="button"
                            onClick={() => setTransport("stdio")}
                            className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                              transport === "stdio"
                                ? "bg-stone-900 text-white"
                                : "text-stone-600 hover:text-stone-900"
                            }`}
                          >
                            Local (stdio)
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => setTransport("streamable_http")}
                          className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                            transport === "streamable_http"
                              ? "bg-stone-900 text-white"
                              : "text-stone-600 hover:text-stone-900"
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
                          <span className="mb-1 block font-medium text-stone-700">
                            Name
                          </span>
                          <input
                            type="text"
                            required
                            maxLength={50}
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            placeholder="Local Notes"
                            className="w-full rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 text-xs focus:border-stone-400 focus:outline-none"
                          />
                        </label>

                        <label className="block">
                          <span className="mb-1 block font-medium text-stone-700">
                            Command
                          </span>
                          <input
                            type="text"
                            required
                            value={command}
                            onChange={(e) => setCommand(e.target.value)}
                            placeholder="npx"
                            className="w-full rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 font-mono text-xs focus:border-stone-400 focus:outline-none"
                          />
                        </label>
                      </div>

                      <label className="block">
                        <span className="mb-1 block font-medium text-stone-700">
                          Arguments (one per line)
                        </span>
                        <textarea
                          rows={3}
                          value={argsText}
                          onChange={(e) => setArgsText(e.target.value)}
                          placeholder={"-y\n@modelcontextprotocol/server-filesystem\n/Users/me/notes"}
                          className="w-full rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 font-mono text-xs focus:border-stone-400 focus:outline-none"
                        />
                      </label>

                      <div>
                        <div className="mb-1 flex items-center justify-between">
                          <span className="font-medium text-stone-700">
                            Environment variables
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setEnvRows((prev) => [...prev, { key: "", value: "" }])
                            }
                            className="text-[11px] font-medium text-stone-600 hover:text-stone-900"
                          >
                            + Add variable
                          </button>
                        </div>
                        {editingServer && editingServer.env_keys.length > 0 && (
                          <p className="mb-1.5 text-[11px] text-stone-500">
                            Saved keys:{" "}
                            <span className="font-mono">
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
                                      i === idx ? { ...item, key: e.target.value } : item,
                                    ),
                                  )
                                }
                                placeholder="KEY"
                                className="w-2/5 rounded-lg border border-stone-200 bg-white px-2 py-1 font-mono text-[11px] focus:border-stone-400 focus:outline-none"
                              />
                              <input
                                type="password"
                                value={row.value}
                                onChange={(e) =>
                                  setEnvRows((prev) =>
                                    prev.map((item, i) =>
                                      i === idx ? { ...item, value: e.target.value } : item,
                                    ),
                                  )
                                }
                                placeholder="value"
                                className="flex-1 rounded-lg border border-stone-200 bg-white px-2 py-1 font-mono text-[11px] focus:border-stone-400 focus:outline-none"
                              />
                              <button
                                type="button"
                                onClick={() =>
                                  setEnvRows((prev) => prev.filter((_, i) => i !== idx))
                                }
                                aria-label="Remove variable"
                                className="rounded p-1 text-stone-400 hover:bg-stone-200 hover:text-stone-700"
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
                        <span className="mb-1 block font-medium text-stone-700">
                          Name
                        </span>
                        <input
                          type="text"
                          required
                          maxLength={50}
                          value={name}
                          onChange={(e) => setName(e.target.value)}
                          placeholder="GitHub Remote"
                          className="w-full rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 text-xs focus:border-stone-400 focus:outline-none"
                        />
                      </label>

                      <label className="block">
                        <span className="mb-1 block font-medium text-stone-700">
                          Server URL (Streamable HTTP)
                        </span>
                        <input
                          type="url"
                          required
                          value={url}
                          onChange={(e) => setUrl(e.target.value)}
                          placeholder="https://api.githubcopilot.com/mcp/"
                          className="w-full rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 font-mono text-xs focus:border-stone-400 focus:outline-none"
                        />
                      </label>

                      <div>
                        <div className="mb-1 flex items-center justify-between">
                          <span className="font-medium text-stone-700">
                            HTTP headers
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setHeaderRows((prev) => [...prev, { key: "", value: "" }])
                            }
                            className="text-[11px] font-medium text-stone-600 hover:text-stone-900"
                          >
                            + Add header
                          </button>
                        </div>
                        {editingServer && editingServer.header_keys.length > 0 && (
                          <p className="mb-1.5 text-[11px] text-stone-500">
                            Saved header keys:{" "}
                            <span className="font-mono">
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
                                      i === idx ? { ...item, key: e.target.value } : item,
                                    ),
                                  )
                                }
                                placeholder="Authorization"
                                className="w-2/5 rounded-lg border border-stone-200 bg-white px-2 py-1 font-mono text-[11px] focus:border-stone-400 focus:outline-none"
                              />
                              <input
                                type="password"
                                value={row.value}
                                onChange={(e) =>
                                  setHeaderRows((prev) =>
                                    prev.map((item, i) =>
                                      i === idx ? { ...item, value: e.target.value } : item,
                                    ),
                                  )
                                }
                                placeholder="Bearer ..."
                                className="flex-1 rounded-lg border border-stone-200 bg-white px-2 py-1 font-mono text-[11px] focus:border-stone-400 focus:outline-none"
                              />
                              <button
                                type="button"
                                onClick={() =>
                                  setHeaderRows((prev) => prev.filter((_, i) => i !== idx))
                                }
                                aria-label="Remove header"
                                className="rounded p-1 text-stone-400 hover:bg-stone-200 hover:text-stone-700"
                              >
                                <X className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          ))}
                        </div>
                      </div>
                    </>
                  )}

                  <div className="flex items-center justify-between pt-1">
                    <label className="inline-flex items-center gap-2 text-stone-700">
                      <input
                        type="checkbox"
                        checked={enabled}
                        onChange={(e) => setEnabled(e.target.checked)}
                        className="rounded border-stone-300"
                      />
                      Enabled
                    </label>

                    <button
                      type="submit"
                      disabled={submitting}
                      className="rounded-lg bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-stone-700 disabled:opacity-50"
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
                <p className="py-8 text-center text-xs text-stone-500">
                  Loading MCP servers...
                </p>
              ) : servers.length === 0 ? (
                <p className="py-8 text-center text-xs text-stone-500">
                  No MCP servers configured yet. Add a local stdio server to give Gemini tools.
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
                        className="rounded-xl border border-stone-200 bg-white p-3"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span
                                className={`h-2 w-2 shrink-0 rounded-full ${statusDotClass(server.status)}`}
                                title={server.status}
                              />
                              <span className="truncate text-sm font-medium text-stone-900">
                                {server.name}
                              </span>
                              <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] text-stone-500">
                                {server.transport}
                              </span>
                              {!server.enabled && (
                                <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] text-stone-500">
                                  disabled
                                </span>
                              )}
                            </div>

                            <p className="mt-1 truncate font-mono text-[11px] text-stone-500">
                              {server.transport === "streamable_http"
                                ? server.url
                                : `${server.command ?? ""} ${server.args.join(" ")}`}
                            </p>

                            {server.transport === "stdio" &&
                              server.env_keys.length > 0 && (
                                <p className="mt-0.5 text-[11px] text-stone-400">
                                  Env keys:{" "}
                                  <span className="font-mono">
                                    {server.env_keys.join(", ")}
                                  </span>
                                </p>
                              )}

                            {server.transport === "streamable_http" &&
                              server.header_keys.length > 0 && (
                                <p className="mt-0.5 text-[11px] text-stone-400">
                                  Header keys:{" "}
                                  <span className="font-mono">
                                    {server.header_keys.join(", ")}
                                  </span>
                                </p>
                              )}

                            {server.error_detail && (
                              <p className="mt-1 text-[11px] text-rose-600">
                                {server.error_detail}
                              </p>
                            )}
                          </div>

                          <div className="flex shrink-0 items-center gap-1.5">
                            {isConnected ? (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void onDisconnectServer(server.id)}
                                className="inline-flex items-center gap-1 rounded-lg border border-stone-200 bg-white px-2.5 py-1 text-[11px] font-medium text-stone-700 hover:bg-stone-100 disabled:opacity-50"
                              >
                                <Plug className="h-3 w-3" aria-hidden="true" />
                                Disconnect
                              </button>
                            ) : (
                              <button
                                type="button"
                                disabled={isBusy || !server.enabled}
                                onClick={() => void onConnectServer(server.id)}
                                className="inline-flex items-center gap-1 rounded-lg bg-stone-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-stone-700 disabled:opacity-50"
                              >
                                <PlugZap className="h-3 w-3" aria-hidden="true" />
                                {isBusy ? "Connecting..." : "Connect"}
                              </button>
                            )}

                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => openEditForm(server)}
                              aria-label={`Edit ${server.name}`}
                              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-stone-500 hover:bg-stone-100 hover:text-stone-900 disabled:opacity-50"
                            >
                              <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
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
                                  className="rounded-md bg-rose-600 px-2 py-1 text-[10px] font-medium text-white hover:bg-rose-700"
                                >
                                  Delete
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteId(null)}
                                  className="rounded-md px-1.5 py-1 text-[10px] text-stone-500 hover:bg-stone-100"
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
                                className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-stone-500 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                              >
                                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            )}
                          </div>
                        </div>

                        {isConnected && (
                          <div className="mt-2 border-t border-stone-100 pt-2">
                            <button
                              type="button"
                              onClick={() => void handleToggleTools(server)}
                              className="inline-flex items-center gap-1 text-[11px] font-medium text-stone-600 hover:text-stone-900"
                            >
                              {toolsExpanded ? (
                                <ChevronDown className="h-3 w-3" aria-hidden="true" />
                              ) : (
                                <ChevronRight className="h-3 w-3" aria-hidden="true" />
                              )}
                              {server.tool_count}{" "}
                              {server.tool_count === 1 ? "tool" : "tools"} discovered
                            </button>

                            {toolsExpanded && (
                              <ul className="mt-2 space-y-1.5">
                                {discoveredTools.map((tool) => (
                                  <li
                                    key={tool.qualified_name}
                                    className="rounded-lg bg-stone-50 px-2.5 py-1.5 text-[11px]"
                                  >
                                    <code className="font-mono font-medium text-stone-800">
                                      {tool.name}
                                    </code>
                                    {tool.description && (
                                      <p className="mt-0.5 text-stone-500">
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
            <p className="py-8 text-center text-xs text-stone-500">
              No always-allowed tools yet. Click &ldquo;Always allow&rdquo; on a tool prompt to save a rule here.
            </p>
          ) : (
            <ul className="divide-y divide-stone-100 rounded-xl border border-stone-200 bg-white">
              {rules.map((rule) => (
                <li
                  key={rule.id}
                  className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[11px] font-medium text-stone-600">
                      {rule.server_name}
                    </span>
                    <code className="truncate font-mono text-stone-800">
                      {rule.tool_name}
                    </code>
                  </div>
                  <button
                    type="button"
                    onClick={() => void onRevokeRule(rule.id)}
                    className="shrink-0 rounded-lg border border-stone-200 px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-50"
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
