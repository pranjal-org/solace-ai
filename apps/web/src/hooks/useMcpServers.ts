import { useCallback, useEffect, useMemo, useState } from "react";
import {
  type McpServer,
  type McpServerCreateRequest,
  type McpServerUpdateRequest,
  type McpToolInfo,
  type ToolApprovalRule,
  connectMcpServer,
  createMcpServer,
  deleteMcpServer,
  deleteToolApprovalRule,
  disconnectMcpServer,
  listMcpServerTools,
  listMcpServers,
  listToolApprovalRules,
  updateMcpServer,
} from "../lib/api";

function toErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

/** Return shape of the `useMcpServers` hook. */
export interface UseMcpServersResult {
  servers: McpServer[];
  rules: ToolApprovalRule[];
  toolsByServerId: Record<string, McpToolInfo[]>;
  loading: boolean;
  busyServerId: string | null;
  error: string | null;
  connectedServerCount: number;
  connectedToolCount: number;
  refresh: () => void;
  addServer: (request: McpServerCreateRequest) => Promise<McpServer | null>;
  editServer: (
    mcpServerId: string,
    request: McpServerUpdateRequest,
  ) => Promise<McpServer | null>;
  removeServer: (mcpServerId: string) => Promise<boolean>;
  connectServer: (mcpServerId: string) => Promise<boolean>;
  disconnectServer: (mcpServerId: string) => Promise<boolean>;
  loadServerTools: (mcpServerId: string) => Promise<McpToolInfo[]>;
  revokeRule: (ruleId: string) => Promise<boolean>;
  dismissError: () => void;
}

/**
 * Manage configured MCP servers, live connection status, discovered tools, and
 * saved 'Always allow' permission rules.
 */
export function useMcpServers(enabled: boolean): UseMcpServersResult {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [rules, setRules] = useState<ToolApprovalRule[]>([]);
  const [toolsByServerId, setToolsByServerId] = useState<
    Record<string, McpToolInfo[]>
  >({});
  const [loading, setLoading] = useState(false);
  const [busyServerId, setBusyServerId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!enabled) {
      setServers([]);
      setRules([]);
      setToolsByServerId({});
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);

    Promise.all([
      listMcpServers(controller.signal),
      listToolApprovalRules(controller.signal),
    ])
      .then(([serverList, ruleList]) => {
        setServers(serverList);
        setRules(ruleList);
        setError(null);
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        setError(toErrorMessage(err, "Unable to load MCP configuration."));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [enabled, reloadToken]);

  const refresh = useCallback(() => {
    setReloadToken((token) => token + 1);
  }, []);

  const dismissError = useCallback(() => {
    setError(null);
  }, []);

  const addServer = useCallback(
    async (request: McpServerCreateRequest): Promise<McpServer | null> => {
      setError(null);
      try {
        const created = await createMcpServer(request);
        setServers((prev) =>
          [...prev, created].sort((a, b) => a.name.localeCompare(b.name)),
        );
        return created;
      } catch (err) {
        setError(toErrorMessage(err, "Unable to add MCP server."));
        return null;
      }
    },
    [],
  );

  const editServer = useCallback(
    async (
      mcpServerId: string,
      request: McpServerUpdateRequest,
    ): Promise<McpServer | null> => {
      setBusyServerId(mcpServerId);
      setError(null);
      try {
        const updated = await updateMcpServer(mcpServerId, request);
        setServers((prev) =>
          prev
            .map((server) => (server.id === mcpServerId ? updated : server))
            .sort((a, b) => a.name.localeCompare(b.name)),
        );
        if (!updated.enabled) {
          setToolsByServerId((prev) => {
            const next = { ...prev };
            delete next[mcpServerId];
            return next;
          });
        }
        return updated;
      } catch (err) {
        setError(toErrorMessage(err, "Unable to update MCP server."));
        return null;
      } finally {
        setBusyServerId(null);
      }
    },
    [],
  );

  const removeServer = useCallback(
    async (mcpServerId: string): Promise<boolean> => {
      setBusyServerId(mcpServerId);
      setError(null);
      try {
        await deleteMcpServer(mcpServerId);
        setServers((prev) => prev.filter((s) => s.id !== mcpServerId));
        setRules((prev) => prev.filter((r) => r.mcp_server_id !== mcpServerId));
        setToolsByServerId((prev) => {
          const next = { ...prev };
          delete next[mcpServerId];
          return next;
        });
        return true;
      } catch (err) {
        setError(toErrorMessage(err, "Unable to delete MCP server."));
        return false;
      } finally {
        setBusyServerId(null);
      }
    },
    [],
  );

  const loadServerTools = useCallback(
    async (mcpServerId: string): Promise<McpToolInfo[]> => {
      try {
        const tools = await listMcpServerTools(mcpServerId);
        setToolsByServerId((prev) => ({ ...prev, [mcpServerId]: tools }));
        return tools;
      } catch (err) {
        setError(toErrorMessage(err, "Unable to load discovered tools."));
        return [];
      }
    },
    [],
  );

  const connectServer = useCallback(
    async (mcpServerId: string): Promise<boolean> => {
      setBusyServerId(mcpServerId);
      setError(null);
      try {
        const updated = await connectMcpServer(mcpServerId);
        setServers((prev) =>
          prev.map((server) => (server.id === mcpServerId ? updated : server)),
        );
        const tools = await listMcpServerTools(mcpServerId);
        setToolsByServerId((prev) => ({ ...prev, [mcpServerId]: tools }));
        return true;
      } catch (err) {
        setError(toErrorMessage(err, "Unable to connect to MCP server."));
        refresh();
        return false;
      } finally {
        setBusyServerId(null);
      }
    },
    [refresh],
  );

  const disconnectServer = useCallback(
    async (mcpServerId: string): Promise<boolean> => {
      setBusyServerId(mcpServerId);
      setError(null);
      try {
        const updated = await disconnectMcpServer(mcpServerId);
        setServers((prev) =>
          prev.map((server) => (server.id === mcpServerId ? updated : server)),
        );
        setToolsByServerId((prev) => {
          const next = { ...prev };
          delete next[mcpServerId];
          return next;
        });
        return true;
      } catch (err) {
        setError(toErrorMessage(err, "Unable to disconnect MCP server."));
        return false;
      } finally {
        setBusyServerId(null);
      }
    },
    [],
  );

  const revokeRule = useCallback(async (ruleId: string): Promise<boolean> => {
    setError(null);
    try {
      await deleteToolApprovalRule(ruleId);
      setRules((prev) => prev.filter((rule) => rule.id !== ruleId));
      return true;
    } catch (err) {
      setError(toErrorMessage(err, "Unable to revoke permission rule."));
      return false;
    }
  }, []);

  const { connectedServerCount, connectedToolCount } = useMemo(() => {
    let serverCount = 0;
    let toolCount = 0;
    for (const server of servers) {
      if (server.status === "connected") {
        serverCount += 1;
        toolCount += server.tool_count;
      }
    }
    return {
      connectedServerCount: serverCount,
      connectedToolCount: toolCount,
    };
  }, [servers]);

  return {
    servers,
    rules,
    toolsByServerId,
    loading,
    busyServerId,
    error,
    connectedServerCount,
    connectedToolCount,
    refresh,
    addServer,
    editServer,
    removeServer,
    connectServer,
    disconnectServer,
    loadServerTools,
    revokeRule,
    dismissError,
  };
}
