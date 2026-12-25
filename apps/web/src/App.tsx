import { useEffect, useState } from "react";
import {
  API_BASE_URL,
  type ConfigResponse,
  getConfig,
  getHealth,
} from "./lib/api";

type ConnectionState =
  | { status: "loading" }
  | { status: "connected"; config: ConfigResponse }
  | { status: "error"; message: string };

export function App() {
  const [state, setState] = useState<ConnectionState>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;

    async function checkBackend() {
      try {
        await getHealth();
        const config = await getConfig();
        if (!cancelled) {
          setState({ status: "connected", config });
        }
      } catch (err) {
        if (!cancelled) {
          setState({
            status: "error",
            message:
              err instanceof Error ? err.message : "Unable to reach backend.",
          });
        }
      }
    }

    void checkBackend();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold tracking-tight text-stone-900">
            solace-ai
          </h1>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
              state.status === "connected"
                ? "bg-emerald-50 text-emerald-700"
                : state.status === "error"
                  ? "bg-rose-50 text-rose-700"
                  : "bg-stone-100 text-stone-600"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                state.status === "connected"
                  ? "bg-emerald-500"
                  : state.status === "error"
                    ? "bg-rose-500"
                    : "bg-stone-400"
              }`}
            />
            {state.status === "connected"
              ? "Connected"
              : state.status === "error"
                ? "Offline"
                : "Checking"}
          </span>
        </div>

        <p className="mt-2 text-sm text-stone-500">
          Backend: <code className="text-stone-700">{API_BASE_URL}</code>
        </p>

        {state.status === "connected" && (
          <dl className="mt-5 grid grid-cols-2 gap-3 border-t border-stone-100 pt-4 text-sm">
            <div>
              <dt className="text-stone-400">Mode</dt>
              <dd className="font-medium text-stone-800">
                {state.config.runtime_mode}
              </dd>
            </div>
            <div>
              <dt className="text-stone-400">Provider</dt>
              <dd className="font-medium text-stone-800">
                {state.config.provider}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-stone-400">Model</dt>
              <dd className="font-mono text-xs font-medium text-stone-800">
                {state.config.model}
              </dd>
            </div>
          </dl>
        )}

        {state.status === "error" && (
          <p className="mt-4 rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
            {state.message}
          </p>
        )}
      </div>
    </main>
  );
}
