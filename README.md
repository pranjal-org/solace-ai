# solace-ai

An open-source, self-hostable AI chat workspace and **Model Context Protocol (MCP)** platform inspired by Claude Desktop. It pairs a **reusable FastAPI + async PostgreSQL backend** (`apps/server`) and a **React 19 + TypeScript + Tailwind CSS v4 web app** (`apps/web`) with a standalone **Streamable HTTP Web Search & Reader MCP server** (`apps/web-mcp`).

## Features

- **Streaming chat & chronological timeline:** Token-by-token SSE streaming with mid-stream **Stop** cancellation, backed by a unified `blocks` model that renders interleaved **Thinking** blocks, grouped parallel tool calls, and Markdown responses in exact execution order.
- **Unified OpenAI-compatible provider layer:** Uses a single `OpenAICompatibleProvider` to stream normal chat via **Google Gemini** (`gemini-3.1-flash-lite` by default, with reasoning traces and thought-signature round-tripping) and optionally route **Deep Research** to **OpenRouter** (e.g., `:free` models), with the active model displayed live in the composer.
- **MCP client (`stdio` & Streamable HTTP):** Connect local subprocess or remote Streamable HTTP MCP servers with startup auto-connect, inline tool approval cards (`Allow once` / `Always allow` / `Deny`), persistent approval rules, header secret masking, and collapsible Markdown-rendered tool outputs.
- **OAuth 2.1 + PKCE (`S256`) for remote MCP servers:** Built-in authorization flow with Dynamic Client Registration (plus optional pre-registered client credentials), PostgreSQL-backed token storage, popup sign-in, and unified disconnect/token cleanup.
- **Deep Research mode:** Free-form multi-round research agent (up to `15` LLM rounds) powered by the `web-mcp` server, featuring an explicit human-in-the-loop **plan approval gate**, scoped auto-approved web tools, live round-budget tracking, and a forced final synthesis pass with one-per-line source citations.
- **Standalone Web Search & Reader MCP server (`apps/web-mcp`):** Keyless DuckDuckGo search (`web_search`, `1–5` results, `general`/`news`) and Markdown page extraction (`read_webpage`, strictly capped at `40,000` characters) served over Streamable HTTP with SSRF protection.
- **Observability & cost tracking:** OpenTelemetry integration via **Pydantic Logfire** (`chat.turn`, `mcp.tool_call`, `mcp.tool_approval`, and `research.plan_approval` spans) plus a live per-chat token and USD cost readout (input, output, and thinking tokens; `:free` models priced at `$0.00`).
- **Rich Markdown & thread management:** Safe GFM rendering with syntax-highlighted code blocks and **Copy**, concurrent LLM-generated short thread titles, inline rename (`≤ 50` chars), one-click delete, debounced title search, and `?thread=<id>` URL sync.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages Python 3.12+ automatically)
- [Node.js](https://nodejs.org/) LTS (with `npm`)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (for local PostgreSQL) — or your own PostgreSQL 17+ instance

## Quickstart

1. **Clone the repo and create your `.env` file:**
   ```bash
   git clone https://github.com/pranjal-org/solace-ai.git
   cd solace-ai
   cp .env.example .env
   ```
   Open `.env` and set `GEMINI_API_KEY` (and optionally `OPENROUTER_API_KEY` / `OPENROUTER_MODEL` for Deep Research, and `LOGFIRE_TOKEN` for observability).

2. **Install backend, `web-mcp`, and frontend dependencies:**
   ```bash
   make setup
   ```

3. **Start PostgreSQL, run migrations, and launch all services** *(ensure Docker Desktop is running)*:
   ```bash
   make dev
   ```
   This starts `postgres:17-alpine` bound to `127.0.0.1:5432` (database `solace`), runs `alembic upgrade head`, and starts:
   - **Web app:** http://127.0.0.1:5173
   - **FastAPI API docs (`local` mode only):** http://127.0.0.1:8000/docs
   - **Web Search & Reader MCP server:** http://127.0.0.1:8100/mcp

4. **Enable Deep Research:**
   Open **MCP Tools** in the app and add a remote **Streamable HTTP** server pointing to `http://127.0.0.1:8100/mcp`, connect it, and toggle **Deep Research** in the composer. On subsequent startups, enabled MCP servers that do not require interactive OAuth sign-in auto-connect automatically.

   *(Using your own PostgreSQL? Set `DATABASE_URL` in `.env`, run `make migrate`, and start `apps/server`, `apps/web-mcp`, and `apps/web` separately.)*

## Configuration (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RUNTIME_MODE` | `local` | `local` (docs enabled, raw errors) or `hosted` (docs/OpenAPI off, sanitized errors, strict CORS, SSRF guards, security headers) |
| `GEMINI_API_KEY` | *(required for chat)* | Google AI Studio API key (stays server-side only) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Default Gemini model ID used for streaming chat and auto-titling |
| `GEMINI_THINKING_LEVEL` | *(unset)* | Optional Gemini reasoning level: `minimal` \| `low` \| `medium` \| `high` |
| `OPENROUTER_API_KEY` | *(unset)* | Optional OpenRouter API key; when set, Deep Research routes through OpenRouter |
| `OPENROUTER_MODEL` | `z-ai/glm-5.3:free` | OpenRouter model ID used for Deep Research (models ending in `:free` are priced at `$0.00`) |
| `LOGFIRE_TOKEN` | *(unset)* | Optional Pydantic Logfire token for OpenTelemetry span export |
| `ENABLE_LOCAL_MCP_STDIO` | `true` (`local`) / `false` (`hosted`) | Controls whether local `stdio` MCP subprocess servers are allowed |
| `MCP_TOOL_TIMEOUT_SECONDS` | `30` | Timeout per MCP tool execution |
| `MCP_MAX_TOOL_ITERATIONS` | `4` | Max LLM tool-call rounds for standard chat (Deep Research allows up to `15`) |
| `SERVER_HOST` | `127.0.0.1` | Backend host |
| `SERVER_PORT` | `8000` | Backend port |
| `API_BASE_URL` | *(unset)* | Optional public backend URL used to build the OAuth callback URL (`<base>/api/mcp/oauth/callback`) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed origins (cannot contain `*` when `RUNTIME_MODE=hosted`) |
| `DATABASE_URL` | `postgresql+asyncpg://solace:solace@127.0.0.1:5432/solace` | SQLAlchemy 2.0 async PostgreSQL connection URL |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://solace:solace@127.0.0.1:5432/solace_test` | Optional override for test database (auto-created by `pytest`) |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Backend base URL read by the Vite frontend |

> **Tip:** Restart the backend server after editing `.env` — `uvicorn --reload` only watches Python files.

## Running Tests

Make sure PostgreSQL is running (`make db`), then run:

```bash
make test
```

This runs:
- `apps/server` `pytest` suite (auto-creating `solace_test`, applying migrations, truncating tables between tests)
- `apps/web-mcp` `pytest` suite
- `apps/web` TypeScript check and production build (`tsc --noEmit && vite build`)

## Useful Commands

| Command | Description |
| :--- | :--- |
| `make help` | List all targets |
| `make setup` | Install backend, `web-mcp` (`uv`), and frontend (`npm`) dependencies |
| `make db` | Start local PostgreSQL container and wait until healthy |
| `make db-stop` | Stop PostgreSQL container (data persists in Docker volume) |
| `make migrate` | Apply pending Alembic migrations (`alembic upgrade head`) |
| `make dev` | Start PostgreSQL, run migrations, FastAPI backend, `web-mcp`, and Vite frontend |
| `make server` | Start PostgreSQL, run migrations, and run FastAPI backend |
| `make web-mcp` | Run Web Search + Reader MCP server (`http://127.0.0.1:8100/mcp`) |
| `make web` | Run Vite frontend only |
| `make test` | Run backend tests, `web-mcp` tests, and frontend typecheck + build |

## Architecture & Repository Layout

```text
solace-ai/
├── apps/
│   ├── server/                 # Reusable FastAPI backend
│   │   ├── alembic/            # Async PostgreSQL migrations (0001–0006)
│   │   ├── src/solace/
│   │   │   ├── api/            # Thin HTTP/SSE route handlers (threads, messages, MCP, OAuth)
│   │   │   ├── db/             # SQLAlchemy models & async session factory
│   │   │   ├── providers/      # LLMProvider protocol, OpenAICompatibleProvider & pricing
│   │   │   ├── repositories/   # Database queries & thread helpers
│   │   │   ├── schemas/        # Pydantic request/response contracts
│   │   │   └── services/       # Streaming chat, Deep Research, MCP manager, OAuth, approvals, runs, observability
│   │   └── tests/              # Mirrored pytest suite
│   ├── web/                    # React 19 + Vite + TypeScript + Tailwind v4
│   │   └── src/
│   │       ├── components/     # Sidebar, composer, thinking, tool/plan approval cards, MCP modal, usage
│   │       ├── hooks/          # Thread, message, stream, MCP & usage state hooks
│   │       └── lib/            # Typed API/SSE client & formatters
│   └── web-mcp/                # Standalone Streamable HTTP Web Search & Reader MCP server
│       ├── src/web_mcp/        # DuckDuckGo search, trafilatura reader & MCPServer entrypoint
│       └── tests/              # Reader, search & server pytest suite
├── docker-compose.yml          # Local PostgreSQL 17 (bound to 127.0.0.1)
├── .env.example                # Shared environment template
└── Makefile                    # Setup, dev & test commands
```

## Security & Self-Hosting Notes

- **Secrets stay server-side:** LLM API keys are never exposed to the browser (`GET /api/config` returns non-secret metadata only), and custom MCP server headers are masked in API responses.
- **Input & tool bounds:** User messages are capped at `5,000` characters, thread titles at `50` characters, `web_search` returns `1–5` results, and `read_webpage` output is strictly capped at `40,000` characters (`45,000` max stored tool result).
- **`hosted` mode hardening:** Disables `/docs`, `/redoc`, and `/openapi.json`; disables local `stdio` MCP servers by default (`403`); enforces SSRF checks on remote MCP URLs; sanitizes `500` and SSE `error` messages; rejects wildcard `CORS_ORIGINS=*`; and sets `X-Content-Type-Options`, `Referrer-Policy`, and `X-Frame-Options` headers.
- **Web Reader SSRF guard:** `apps/web-mcp` blocks private, loopback, link-local, and non-HTTP(S) targets before fetching webpages.
- **No built-in user authentication yet:** If exposing `solace-ai` beyond `localhost`, place it behind a reverse proxy with authentication and HTTPS, and change default PostgreSQL credentials.

## Troubleshooting

- **Docker Desktop isn't running / `Cannot connect to the Docker daemon`:** Open Docker Desktop and wait until the engine status shows running, then re-run `make dev`.
- **Port `5432`, `8000`, `8100`, or `5173` already in use:** Stop the existing process occupying that port (or override `DATABASE_URL` / `SERVER_PORT`).
- **`503 GEMINI_API_KEY is not configured on the server`:** Confirm `GEMINI_API_KEY=...` is saved in root `.env` and restart the backend server.
- **Deep Research returns `409 Conflict`:** Ensure the `web-mcp` server is running (`http://127.0.0.1:8100/mcp`) and connected in **MCP Tools**.
- **OpenRouter `HTTP 429` on `:free` models:** Shared free upstream pools can rate-limit temporarily; switch `OPENROUTER_MODEL` (for example, `openrouter/free`) in `.env` and restart the backend.

## Roadmap

Planned future additions include a Memory MCP server, parallel execution of same-turn tool calls, file & image attachments, LaTeX math rendering, chat export, edit/regenerate/branching, and a thin desktop wrapper (`apps/desktop`).

## License

[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)
