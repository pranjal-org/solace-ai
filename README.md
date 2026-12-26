# solace-ai

An open-source, self-hostable AI chat workspace inspired by Claude Desktop, built on a **reusable FastAPI + PostgreSQL backend** (`apps/server`) and a **React + TypeScript + Tailwind CSS web app** (`apps/web`).

## Features (`v0.1`)

- **Streaming chat:** Token-by-token SSE responses from Google Gemini (`gemini-3.1-flash-lite` by default) with a **Stop** button for mid-stream cancellation that preserves partial output.
- **Collapsible Thinking block:** Auto-expands while reasoning streams, auto-collapses once answer text begins, and persists across reloads.
- **Rich Markdown & code blocks:** Safe GFM rendering (headings, lists, blockquotes, links, scrollable tables) with syntax-highlighted code blocks and one-click **Copy** button.
- **Thread sidebar:** Auto-create on first send, automatic thread titling, inline rename (up to 50 chars), two-step inline delete, debounced full-text search across titles and message content, and `?thread=<id>` URL sync.
- **Per-chat token & cost readout:** Live header badge showing total tokens and estimated USD cost, with a click-to-open breakdown popover (input, output, thinking tokens, and unpriced-message note).
- **Reusable backend:** Clean HTTP + SSE API designed to power both the web UI and a future thin desktop wrapper (`apps/desktop`).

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
   Open `.env` and set your `GEMINI_API_KEY`.

2. **Install backend and frontend dependencies:**
   ```bash
   make setup
   ```

3. **Start PostgreSQL, run migrations, and launch both servers** *(ensure Docker Desktop is running)*:
   ```bash
   make dev
   ```
   This starts `postgres:17-alpine` bound to `127.0.0.1:5432` (database `solace`), runs `alembic upgrade head`, and starts:
   - **Web app:** http://127.0.0.1:5173
   - **FastAPI API docs (`local` mode only):** http://127.0.0.1:8000/docs

   *(Using your own PostgreSQL? Set `DATABASE_URL` in `.env`, run `make migrate`, start the backend with `cd apps/server && uv run uvicorn solace.main:app --reload`, and start the frontend with `make web`.)*

## Configuration (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RUNTIME_MODE` | `local` | `local` (docs enabled, raw errors) or `hosted` (docs/OpenAPI off, sanitized errors, strict CORS + security headers) |
| `GEMINI_API_KEY` | *(required)* | Google Gemini API key (stays server-side only) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini model ID used for streaming chat |
| `GEMINI_THINKING_LEVEL` | *(unset)* | Optional Gemini reasoning level: `minimal` \| `low` \| `medium` \| `high` |
| `SERVER_HOST` | `127.0.0.1` | Backend host |
| `SERVER_PORT` | `8000` | Backend port |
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

This runs backend `pytest` (auto-creating `solace_test`, applying migrations, and truncating tables between tests) and frontend `tsc --noEmit && vite build`.

## Useful Commands

| Command | Description |
| :--- | :--- |
| `make help` | List all targets |
| `make setup` | Install Python (`uv`) and Node (`npm`) dependencies |
| `make db` | Start local PostgreSQL container and wait until healthy |
| `make db-stop` | Stop PostgreSQL container (data persists in Docker volume) |
| `make migrate` | Apply pending Alembic migrations (`alembic upgrade head`) |
| `make server` | Start PostgreSQL, run migrations, and run FastAPI backend |
| `make web` | Run Vite frontend only |
| `make dev` | Start PostgreSQL, run migrations, and run backend + frontend |
| `make test` | Run backend tests and frontend typecheck + build |

## Architecture & Repository Layout

```text
solace-ai/
├── apps/
│   ├── server/                 # Reusable FastAPI backend
│   │   ├── alembic/            # Async PostgreSQL migrations
│   │   ├── src/solace/
│   │   │   ├── api/            # Thin HTTP/SSE route handlers
│   │   │   ├── db/             # SQLAlchemy models & async session factory
│   │   │   ├── providers/      # Abstract LLMProvider, GeminiProvider & pricing
│   │   │   ├── repositories/   # Database queries & auto-title helper
│   │   │   ├── schemas/        # Pydantic request/response contracts
│   │   │   └── services/       # Streaming orchestration & RunRegistry
│   │   └── tests/              # Mirrored pytest suite
│   └── web/                    # React 19 + Vite + TypeScript + Tailwind v4
│       └── src/
│           ├── components/     # Sidebar, header, composer, thinking, markdown, usage
│           ├── hooks/          # Thread, message, stream & usage state hooks
│           └── lib/            # Typed API/SSE client & formatters
├── docker-compose.yml          # Local PostgreSQL 17 (bound to 127.0.0.1)
├── .env.example                # Shared environment template
└── Makefile                    # Common setup/dev/test commands
```

## Security & Self-Hosting Notes

- **API keys stay server-side:** `GEMINI_API_KEY` is never exposed to the browser; `GET /api/config` returns non-secret metadata only.
- **Message & title limits:** User messages are capped at `5,000` characters and thread titles at `50` characters.
- **`hosted` mode hardening:** Disables `/docs`, `/redoc`, and `/openapi.json`, sanitizes `500` and SSE `error` messages, rejects wildcard `CORS_ORIGINS=*`, restricts allowed CORS methods/headers, and sets `X-Content-Type-Options`, `Referrer-Policy`, and `X-Frame-Options` headers.
- **No built-in authentication in `v0.1`:** If exposing `solace-ai` beyond `localhost`, place it behind a reverse proxy with authentication and HTTPS, and change default PostgreSQL credentials.

## Troubleshooting

- **Docker Desktop isn't running / `Cannot connect to the Docker daemon`:** Open Docker Desktop and wait until the engine status shows running, then re-run `make dev`.
- **Port `5432` already in use:** Stop your existing local Postgres service or change `POSTGRES_PORT` / `DATABASE_URL` in `.env`.
- **`503 GEMINI_API_KEY is not configured on the server`:** Confirm `GEMINI_API_KEY=...` is saved in root `.env` and restart the backend server.

## Roadmap (Post-MVP)

Planned future additions include MCP server support with a tool approval flow (`Allow once` / `Always` / `Deny`), additional providers (Anthropic, OpenAI-compatible, Ollama), file/image attachments, LaTeX math, light/dark toggle, chat export, and a thin desktop wrapper (`apps/desktop`).

## License

[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)
