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

> **Note:** The instructions below are for **macOS**. Setup on other operating systems (Linux, Windows/WSL2) follows a similar pattern using each tool's native package manager or official installer.

Install the following tools (commands below use [Homebrew](https://brew.sh/) where available):

- **Git** — to clone the repository:
  ```bash
  brew install git
  ```
  *(Or install Xcode Command Line Tools with `xcode-select --install`, which also provides `git` and `make`.)*
  Verify: `git --version`

- **[uv](https://docs.astral.sh/uv/)** — Python package and environment manager (automatically downloads and manages Python **3.12+** for `apps/server` and `apps/web-mcp`):
  ```bash
  brew install uv
  ```
  *(Or install without Homebrew: `curl -LsSf https://astral.sh/uv/install.sh | sh`.)*
  Verify: `uv --version`

- **[Node.js](https://nodejs.org/) LTS (with `npm`)** — required for the React/Vite frontend (`apps/web`):
  ```bash
  brew install node
  ```
  *(Or use the [official LTS installer](https://nodejs.org/).)*
  Verify: `node --version && npm --version`

- **[Docker Desktop](https://www.docker.com/products/docker-desktop/)** *(or your own PostgreSQL 17+ instance)* — runs the local `postgres:17-alpine` database via `docker-compose.yml`:
  ```bash
  brew install --cask docker
  ```
  Launch **Docker Desktop** from Applications and wait until the engine is running.
  Verify: `docker --version && docker compose version`

- **`make`** — runs the shortcut targets in [`Makefile`](Makefile) (usually pre-installed via Xcode Command Line Tools):
  ```bash
  xcode-select --install
  ```
  Verify: `make --version`

## Setup

Follow these steps to enable **chat**, **Deep Research**, and *(optionally)* **observability**.

### 1. Clone the repository and create `.env`

```bash
git clone https://github.com/pranjal-org/solace-ai.git
cd solace-ai
cp .env.example .env
```

### 2. Configure API keys in `.env`

Open the root `.env` file and configure the keys below:

- **Required for chat (Google Gemini):**
  1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and create an API key.
  2. Set it in `.env`:
     ```bash
     GEMINI_API_KEY=your_gemini_api_key
     ```
  This powers normal streaming chat, automatic thread title generation, and serves as the fallback model for Deep Research.

- ***(Optional)* OpenRouter for Deep Research:**
  Lighter models may skip reading full webpages and rely too heavily on search snippets. To route Deep Research to a stronger model (including free OpenRouter models) while keeping normal chat on Gemini, create a key at [OpenRouter](https://openrouter.ai/keys) and add:
  ```bash
  OPENROUTER_API_KEY=your_openrouter_api_key
  OPENROUTER_MODEL=openrouter/free
  ```
  - When `OPENROUTER_API_KEY` is set, toggling **Deep Research** switches the active model badge in the chat composer live to `OPENROUTER_MODEL` (default if unset: `z-ai/glm-5.3:free`).
  - When `OPENROUTER_API_KEY` is unset, Deep Research uses your configured Gemini model.
  - Models ending in `:free` are tracked at `$0.00` in the usage readout.

- ***(Optional)* Pydantic Logfire for observability:**
  To export OpenTelemetry spans automatically, create a project in [Pydantic Logfire](https://logfire.pydantic.dev/), generate a write token, and add:
  ```bash
  LOGFIRE_TOKEN=your_logfire_token
  ```
  Spans are exported under service name `solace-ai`:
  - `chat.turn` (mode, provider, model, token counts, cost)
  - `research.plan_approval` (Deep Research plan approval decision)
  - `mcp.tool_approval` (tool approval decision)
  - `mcp.tool_call` (server, tool name, duration, error status)

  *(When `LOGFIRE_TOKEN` is unset or during `pytest`, span export is automatically disabled.)*

> **Note:** Restart the backend after editing `.env` — `uvicorn --reload` only watches Python files.

### 3. Install dependencies

```bash
make setup
```

This installs dependencies for `apps/server` (`uv`), `apps/web-mcp` (`uv`), and `apps/web` (`npm`).

### 4. Start PostgreSQL, run migrations, and launch all services

Ensure Docker Desktop (or the Docker daemon) is running, then run:

```bash
make dev
```

This starts `postgres:17-alpine` bound to `127.0.0.1:5432` (database `solace`), runs `alembic upgrade head`, and starts:
- **Web app:** http://127.0.0.1:5173
- **FastAPI API docs (`local` mode only):** http://127.0.0.1:8000/docs
- **Web Search & Reader MCP server:** http://127.0.0.1:8100/mcp

*(Using your own PostgreSQL? Set `DATABASE_URL` in `.env`, run `make migrate`, and launch the three services separately with `cd apps/server && uv run uvicorn solace.main:app --reload`, `make web-mcp`, and `make web`.)*

### 5. Start chatting

Open http://127.0.0.1:5173, type a message, and press **Return**. Normal chat works immediately once `GEMINI_API_KEY` is configured.

### 6. Connect `web-mcp` in the UI to enable Deep Research

`make dev` already runs the bundled **Web Search & Reader MCP server** (`apps/web-mcp`) on `http://127.0.0.1:8100/mcp`. Register it once in the UI:

1. Click **`Tools & MCP`** at the bottom of the left sidebar.
2. Under the **`Servers`** tab, click **`Add server`**.
3. Fill in the form:
   | Field | Value |
   | :--- | :--- |
   | **Transport** | **`Remote (HTTP)`** |
   | **Name** | `Web Search` *(any name up to 50 chars works — Deep Research checks for the discovered tool names `web_search` and `read_webpage`, not the server name)* |
   | **Server URL (Streamable HTTP)** | `http://127.0.0.1:8100/mcp` |
   | **Authentication** | **`None / Headers`** *(no headers needed)* |
   | **Enabled** | Checked |
4. Click **`Add server`**, then click **`Connect`** on the new server card.
5. Confirm you see a green status dot and **`2 tools discovered`**. Expand it to verify both tools appear:
   - `web_search` — DuckDuckGo web/news search (`1–5` results per call)
   - `read_webpage` — fetches a public URL and extracts Markdown (capped at `40,000` characters)

> **Auto-connect:** On future backend startups, enabled MCP servers that do not require interactive OAuth sign-in auto-connect automatically (HTTP servers retry once after 2 seconds while `web-mcp` finishes starting).

*(If you run `web-mcp` standalone on another host or port: `uv run --directory apps/web-mcp web-mcp --host 127.0.0.1 --port 8100`.)*

### 7. Run a Deep Research query

1. Click the **`Deep Research`** pill button in the chat composer *(it resets back to normal chat automatically after sending)*.
2. Enter your research question and press **Return** (or click Send).
3. Review the inline **`Proposed research plan`** card and click **`Start research`** (or **`Cancel`**).
4. Once approved, the agent runs up to **`15` LLM rounds** with `web_search` and `read_webpage` scoped and auto-approved (only for that Deep Research turn), tracking remaining rounds as it goes.
5. At completion (or when the round budget is reached), it performs a final synthesis pass and outputs a cited report with sources listed one per line.

## Connecting Other MCP Servers

All MCP servers are configured in **`Tools & MCP`** (bottom-left sidebar):

### Remote HTTP with API key / headers
1. Click **`Add server`** → **`Remote (HTTP)`**.
2. Enter a **Name** and **Server URL (Streamable HTTP)**.
3. Leave **Authentication** on **`None / Headers`**, click **`+ Add header`**, and enter e.g. `Authorization` / `Bearer <token>`.
   *(Header values are stored in PostgreSQL and never returned in API responses — only key names are shown when editing.)*
4. Click **`Add server`**, then **`Connect`**.

### Remote HTTP with OAuth 2.1 + PKCE (`S256`)
1. Click **`Add server`** → **`Remote (HTTP)`**, enter **Name** and **Server URL (Streamable HTTP)**.
2. Switch **Authentication** to **`OAuth 2.1`**.
3. If the provider requires a pre-registered OAuth app, copy the **Callback URL** shown in the form (`http://127.0.0.1:8000/api/mcp/oauth/callback` locally, or `<API_BASE_URL>/api/mcp/oauth/callback`), register it with your provider, then expand **`Advanced (optional pre-registered client)`** to enter **Scopes**, **Client ID**, and **Client Secret**. *(Providers supporting Dynamic Client Registration need no Client ID/Secret.)*
4. Click **`Add server`**, then click **`Sign in`** on the server card to complete authorization in the popup window.
5. Tokens are stored in PostgreSQL. Clicking **`Disconnect`** disconnects the server and clears stored OAuth tokens so the next **`Sign in`** starts cleanly.

### Local `stdio` servers (`local` mode)
1. Click **`Add server`** → **`Local (stdio)`**. *(Disabled by default in `hosted` mode.)*
2. Fill in **Name**, **Command**, **Arguments (one per line)**, and any **Environment variables**:
   - **Name:** `Local Notes`
   - **Command:** `npx`
   - **Arguments:**
     ```text
     -y
     @modelcontextprotocol/server-filesystem
     /path/to/your/notes
     ```
3. Click **`Add server`**, then **`Connect`**.

### Managing tool permissions
During normal chat, every MCP tool call prompts inline with **`Allow once`**, **`Always allow`**, or **`Deny`**. Saved `Always allow` rules can be viewed and removed at any time under **`Tools & MCP` → `Permissions` → `Revoke`**.

## Configuration (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RUNTIME_MODE` | `local` | `local` (docs enabled, raw errors) or `hosted` (docs/OpenAPI off, sanitized errors, strict CORS, SSRF guards, security headers) |
| `GEMINI_API_KEY` | *(required for chat)* | Google AI Studio API key (stays server-side only; used for normal chat, auto-titles, and Deep Research fallback) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Default Gemini model ID used for streaming chat and auto-titling |
| `GEMINI_THINKING_LEVEL` | *(unset)* | Optional Gemini reasoning level: `minimal` \| `low` \| `medium` \| `high` |
| `OPENROUTER_API_KEY` | *(unset)* | Optional OpenRouter API key; when set, Deep Research routes through OpenRouter |
| `OPENROUTER_MODEL` | `z-ai/glm-5.3:free` | OpenRouter model ID used for Deep Research (e.g., `openrouter/free`; models ending in `:free` are priced at `$0.00`) |
| `LOGFIRE_TOKEN` | *(unset)* | Optional Pydantic Logfire write token for OpenTelemetry span export |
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
│   │   │   └── services/       # Streaming chat, Deep Research, MCP manager, OAuth, approvals, runs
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

- **Secrets stay server-side:** LLM API keys are never exposed to the browser (`GET /api/config` returns non-secret metadata only), and custom MCP server headers/env values are never returned in API responses (only key names are shown).
- **Input & tool bounds:** User messages are capped at `5,000` characters, thread titles and MCP server names at `50` characters, `web_search` returns `1–5` results, and `read_webpage` output is strictly capped at `40,000` characters (`45,000` max stored tool result).
- **`hosted` mode hardening:** Disables `/docs`, `/redoc`, and `/openapi.json`; disables local `stdio` MCP servers by default (`403`); enforces SSRF checks on remote MCP URLs; sanitizes `500` and SSE `error` messages; rejects wildcard `CORS_ORIGINS=*`; and sets `X-Content-Type-Options`, `Referrer-Policy`, and `X-Frame-Options` headers.
- **Web Reader SSRF guard:** `apps/web-mcp` blocks private, loopback, link-local, and non-HTTP(S) targets before fetching webpages.
- **No built-in user authentication yet:** If exposing `solace-ai` beyond `localhost`, place it behind a reverse proxy with authentication and HTTPS, and change default PostgreSQL credentials.

## Troubleshooting

- **Docker Desktop isn't running / `Cannot connect to the Docker daemon`:** Open Docker Desktop and wait until the engine status shows running, then re-run `make dev`.
- **`ERROR: [Errno 48] Address already in use` on `5432`, `8000`, `8100`, or `5173`:** A previous dev process is still holding that port. Stop the leftover process (or override `DATABASE_URL` / `SERVER_PORT`).
- **`503 GEMINI_API_KEY is not configured on the server`:** Confirm `GEMINI_API_KEY=...` is saved in root `.env` and restart the backend server.
- **`409 Deep Research requires the Web Search MCP server to be connected`:** Ensure `web-mcp` is running (`http://127.0.0.1:8100/mcp`), added under **`Tools & MCP` → `Servers`**, connected (green dot), and showing both `web_search` and `read_webpage` under **`2 tools discovered`**.
- **`Could not read webpage (<url>): ...` (`HTTP 403`):** Some news/sports sites block automated readers. This message is returned directly to the model so it can pick another source from search results.
- **OpenRouter `HTTP 429` on `:free` models:** Shared free upstream pools can rate-limit temporarily; switch `OPENROUTER_MODEL` to `openrouter/free` (or another free tool-calling model) in `.env` and restart the backend.
- **`Auto-connect failed ... OAuth sign-in required` in server logs:** Expected for an OAuth 2.1 MCP server before you sign in or after its token expires. Open **`Tools & MCP` → `Servers`** and click **`Sign in`**.

## Roadmap

Planned future additions include a Memory MCP server, parallel execution of same-turn tool calls, file & image attachments, LaTeX math rendering, chat export, edit/regenerate/branching, and a thin desktop wrapper (`apps/desktop`).

## License

[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)
