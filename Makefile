.PHONY: install demo web stack db local test test-db lint format lock up down clean

install:        ## Create .venv and install the package with the test tools
	uv venv --allow-existing --python ">=3.11" .venv
	uv pip install --python .venv/bin/python -e ".[dev]"

demo:           ## Run the nine scripted applications in the terminal, nothing to set up
	.venv/bin/agrisim demo

web:            ## Run the console on http://localhost:8000, everything in one process
	AGRISIM_BUS_LATENCY_MS=250 .venv/bin/agrisim web

stack:          ## Run the bus, the MCP servers and the console as local processes
	.venv/bin/agrisim stack

db:             ## Start only PostgreSQL and MongoDB, in Docker, and wait until both are ready
	docker compose up -d --wait postgres mongo

local: db       ## The two databases in Docker, everything else as local processes
	.venv/bin/agrisim stack --docker-db

test:           ## Run the tests that need no database server
	.venv/bin/pytest

test-db: db     ## Run every test, the PostgreSQL and MongoDB ones on the two containers
	AGRISIM_TEST_DATABASE_URL=postgresql://agrisim:agrisim@127.0.0.1:54320/agrisim \
	AGRISIM_TEST_MONGO_URL=mongodb://127.0.0.1:27020 .venv/bin/pytest

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .

format:
	.venv/bin/ruff check --fix .
	.venv/bin/ruff format .

lock:           ## Re-pin requirements.txt (used by the Docker image) from pyproject.toml
	uv pip compile pyproject.toml --universal --python-version 3.11 -o requirements.txt

up:             ## Build and start the full stack in Docker
	docker compose up --build

down:
	docker compose down

clean:          ## Stop the stack and delete its data volumes
	docker compose down --volumes
