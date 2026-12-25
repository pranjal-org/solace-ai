# solace-ai

An open-source, self-hostable AI chat workspace powered by a reusable **FastAPI + PostgreSQL** backend (`apps/server`) and a **React + TypeScript + Tailwind CSS** web app (`apps/web`).

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages Python 3.12+ automatically)
- [Node.js](https://nodejs.org/) LTS (with `npm`)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (for local PostgreSQL) — or your own PostgreSQL 17+ instance

## Local Setup

1. **Clone the repo and create your `.env` file:**
   ```bash
   git clone https://github.com/pranjal-org/solace-ai.git
   cd solace-ai
   cp .env.example .env
   ```
   *(Add your `GEMINI_API_KEY` to `.env` when using live Gemini chat in upcoming milestones.)*

2. **Install backend and frontend dependencies:**
   ```bash
   make setup
   ```

3. **Start PostgreSQL, run migrations, and launch the app** *(make sure Docker Desktop is running)*:
   ```bash
   make dev
   ```
   This starts `postgres:17-alpine` on `127.0.0.1:5432` (database `solace`), runs `alembic upgrade head`, and starts both servers:
   - Web app: http://127.0.0.1:5173
   - FastAPI API docs (`local` mode only): http://127.0.0.1:8000/docs

   *(If you use your own external PostgreSQL instance instead of Docker, run `make migrate`, then start `apps/server` with `uv run uvicorn solace.main:app --reload` and `apps/web` with `make web`.)*

## Running Tests

Make sure PostgreSQL is running (`make db`), then run:

```bash
make test
```

This runs backend `pytest` (automatically creating `solace_test` if needed, running migrations, and truncating tables between tests) and frontend `tsc --noEmit && vite build`.

## Useful Commands

| Command | Description |
| :--- | :--- |
| `make help` | List all targets |
| `make setup` | Install Python (`uv`) and Node (`npm`) dependencies |
| `make db` | Start PostgreSQL container and wait until healthy |
| `make db-stop` | Stop PostgreSQL container (data persists in Docker volume) |
| `make migrate` | Apply pending Alembic migrations (`alembic upgrade head`) |
| `make server` | Start PostgreSQL, run migrations, and run FastAPI backend |
| `make web` | Run Vite frontend only |
| `make dev` | Start PostgreSQL, run migrations, and run backend + frontend |
| `make test` | Run backend tests and frontend typecheck + build |

## Repository Layout

```text
solace-ai/
├── apps/
│   ├── server/          # Reusable Python FastAPI backend (src/solace/, alembic/, tests/)
│   └── web/             # React + Vite + TypeScript + Tailwind CSS frontend
├── docker-compose.yml   # Local PostgreSQL service
├── .env.example         # Shared environment template
└── Makefile             # Common setup/dev/test commands
```

## License

[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)
