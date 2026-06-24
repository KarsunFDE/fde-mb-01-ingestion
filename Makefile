# mb-01 ingestion — developer targets
.PHONY: setup infra down run test validate validate-submission lint clean

PY ?= python3
VENV := .venv
BIN := $(VENV)/bin

setup:  ## create venv + install pinned deps + seed .env
	$(PY) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt
	@test -f .env || cp .env.example .env
	@echo "setup done. activate with: source $(BIN)/activate"

infra:  ## OPTIONAL: start Qdrant + MinIO (starter store is SQLite, no docker needed)
	docker compose up -d

down:   ## stop optional infra
	docker compose down

run:    ## ingest the sample corpus + run the known-answer query (offline)
	BEDROCK_OFFLINE=1 $(BIN)/python -c "from app.ingest import ingest, search; \
r=ingest('data/sample'); print(r); \
print([(h.doc_id,round(h.score,3)) for h in search('How many PTO days?', k=3)])"

test:   ## run contract tests offline (no AWS creds)
	BEDROCK_OFFLINE=1 $(BIN)/pytest -q

validate:            ## run the starter validation gate
	sh scripts/validate.sh --starter

validate-submission: ## run the submission completeness gate (run before opening a PR)
	sh scripts/validate.sh --submission

clean:
	rm -rf $(VENV) .pytest_cache **/__pycache__ data/index.db
