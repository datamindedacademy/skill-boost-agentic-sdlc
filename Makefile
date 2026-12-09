# The scorer and its tests need Python 3.11+: uv brings 3.13, whatever python3 the machine has.
PY := uv run --no-project --python 3.13 python
# The Portal opens an AWS session when it is imported, with your own AWS profile: an expired `aws login` then breaks
# every test. Nothing in the exercise uses AWS, so it stays off.
export DISABLED_AWS := true

.PHONY: help setup setup-backend db run start test score reveal board baseline trainer seal guard-test course-test

help:
	@echo "Participants"
	@echo "  make setup        install the backend (Poetry venv in portal/backend/.venv) and the frontend"
	@echo "  make db           start Postgres outside the devcontainer (docker, port 5432 or POSTGRES_PORT)"
	@echo "  make run          the Portal with sample data on port 3000, the API docs at /api/docs"
	@echo "  make start        start the clock (once, right before you start the task)"
	@echo "  make test         run Portal's own backend tests"
	@echo "  make score        score your run (exit your agent first, so its cost is logged)"
	@echo "  make reveal       after the last score: the bug and PR behind each group, and the failing tests"
	@echo "  make board        rebuild BOARD.md and board.csv from board.jsonl"
	@echo "Trainers"
	@echo "  make trainer      print the trainer notes and the answer key (sealed)"
	@echo "  make baseline     score start, the Portal team's v1 and the reference from the sealed patches"
	@echo "  make seal PROBLEMS=path   re-seal course/hidden.tar.gz.enc"
	@echo "  make guard-test   the guard's tests;  make course-test   every test of the tooling"

setup: setup-backend
	cd portal/frontend && npm ci --no-audit --no-fund

setup-backend:
	cd portal/backend && POETRY_VIRTUALENVS_IN_PROJECT=true uvx --python 3.13 poetry==2.4.1 install --with test

db:
	docker compose -f .devcontainer/compose.yaml up -d --wait db

# No login (OIDC is off): you start as Jane; the user menu has Switch user. The sample data goes into its own
# database, data_product_portal, on the first run; `make run RESET=1` loads it again. In a Codespace, port 3000 is made public: a private port answers
# 401 once the browser's sign-in cookie is stale. It only serves sample data, and the Codespace stops when idle.
# Ctrl-C stops both; run it again after a backend change.
POSTGRES_PORT ?= 5432
RUN_ENV := POSTGRES_SERVER=localhost POSTGRES_PORT=$(POSTGRES_PORT) POSTGRES_USER=postgres POSTGRES_PASSWORD=abc123 \
	POSTGRES_DB=data_product_portal OIDC_ENABLED=false HOST=http://localhost:5050 LOGGING_DIRECTORY=./logs \
	INFRASTRUCTURE_LAMBDA_ARN= DEFAULT_USERNAME=jane.researcher@pharma.com

run:
	cd portal/backend && if [ -n "$(RESET)" ] || ! $(RUN_ENV) .venv/bin/python -c \
		"import sys, sqlalchemy_utils as u; from app.database.database import get_url; sys.exit(not u.database_exists(get_url()))"; \
		then $(RUN_ENV) .venv/bin/python -m app.db_tool init --force sample_data.sql; fi
	sed "s|API_BASE_URL: '[^']*'|API_BASE_URL: ''|" portal/frontend/config.docker.js > portal/frontend/public/config.js
	@echo "Open port 3000, not 5050 (in a Codespace: the Ports tab). The API docs are at /api/docs on 3000."
	trap 'kill 0' INT TERM EXIT; \
		(cd portal/backend && $(RUN_ENV) .venv/bin/python -m uvicorn app.main:app --port 5050) & \
		if [ -n "$$CODESPACE_NAME" ]; then (sleep 8; gh codespace ports visibility 3000:public -c "$$CODESPACE_NAME" \
			>/dev/null 2>&1 || echo "Could not make port 3000 public: set it in the Ports tab.") & fi; \
		cd portal/frontend && npx vite --config vite.run.config.ts

start:
	@$(PY) course/score.py start

test:
	cd portal/backend && .venv/bin/python -m pytest -q -p no:warnings -o env_override_existing_values=0 \
		--deselect tests/app/search_output_ports/test_router.py::TestOutputPortSearchRouter::test_benchmark_output_ports

score:
	@$(PY) course/score.py score

reveal:
	@$(PY) course/score.py reveal

board:
	@$(PY) course/score.py board

baseline:
	@$(PY) course/score.py baseline

trainer:
	@$(PY) course/score.py trainer

seal:
	@test -n "$(PROBLEMS)" || { echo "PROBLEMS=path/to/problems"; exit 1; }
	$(PY) course/sealed.py $(PROBLEMS)

guard-test:
	uvx --python 3.13 pytest -q -p no:cacheprovider course/test_guard.py course/test_guard_review.py

course-test:
	uvx --python 3.13 pytest -q -p no:cacheprovider course
