SERVER_DIR := apps/server
WEB_DIR := apps/web
WEB_MCP_DIR := apps/web-mcp

.PHONY: help setup db db-stop migrate server web web-mcp dev test

help:
	@echo "Available targets:"
	@echo "  make setup    Install backend, web-mcp (uv), and frontend (npm) dependencies"
	@echo "  make db       Start local PostgreSQL via Docker Compose"
	@echo "  make db-stop  Stop local PostgreSQL container"
	@echo "  make migrate  Run Alembic migrations (alembic upgrade head)"
	@echo "  make dev      Start PostgreSQL, run migrations, backend, web-mcp, and frontend"
	@echo "  make server   Start PostgreSQL, run migrations, and run FastAPI backend"
	@echo "  make web      Run Vite frontend only"
	@echo "  make web-mcp  Run Web Search + Reader MCP server (http://127.0.0.1:8100/mcp)"
	@echo "  make test     Run backend, web-mcp tests, and frontend typecheck + build"

setup:
	cd $(SERVER_DIR) && uv sync --extra dev
	cd $(WEB_MCP_DIR) && uv sync --extra dev
	cd $(WEB_DIR) && npm install

db:
	docker compose up -d --wait db

db-stop:
	docker compose stop db

migrate:
	cd $(SERVER_DIR) && uv run alembic upgrade head

server: db migrate
	cd $(SERVER_DIR) && uv run uvicorn solace.main:app --reload

web:
	cd $(WEB_DIR) && npm run dev

web-mcp:
	cd $(WEB_MCP_DIR) && uv run web-mcp

dev: db migrate
	@trap 'kill 0' INT TERM EXIT; \
	(cd $(SERVER_DIR) && uv run uvicorn solace.main:app --reload) & \
	(cd $(WEB_MCP_DIR) && uv run web-mcp) & \
	(cd $(WEB_DIR) && npm run dev) & \
	wait

test:
	cd $(SERVER_DIR) && uv run --extra dev pytest
	cd $(WEB_MCP_DIR) && uv run --extra dev pytest
	cd $(WEB_DIR) && npm run build
