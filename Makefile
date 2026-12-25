SERVER_DIR := apps/server
WEB_DIR := apps/web

.PHONY: help setup server web dev test

help:
	@echo "Available targets:"
	@echo "  make setup   Install backend (uv) and frontend (npm) dependencies"
	@echo "  make dev     Run FastAPI backend and Vite frontend together"
	@echo "  make server  Run FastAPI backend only"
	@echo "  make web     Run Vite frontend only"
	@echo "  make test    Run backend tests and frontend typecheck + build"

setup:
	cd $(SERVER_DIR) && uv sync --extra dev
	cd $(WEB_DIR) && npm install

server:
	cd $(SERVER_DIR) && uv run uvicorn solace.main:app --reload

web:
	cd $(WEB_DIR) && npm run dev

dev:
	@trap 'kill 0' INT TERM EXIT; \
	(cd $(SERVER_DIR) && uv run uvicorn solace.main:app --reload) & \
	(cd $(WEB_DIR) && npm run dev) & \
	wait

test:
	cd $(SERVER_DIR) && uv run --extra dev pytest
	cd $(WEB_DIR) && npm run build
