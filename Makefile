# make dev | test | eval | seed | demo | lint
PY ?= .venv/bin/python
export PYTHONPATH := .

.PHONY: install dev test e2e eval smoke seed demo lint openapi graphs compose check
install:            ## Python + web dependencies
	uv venv -q .venv && uv export --frozen --no-hashes --extra dev -o /tmp/req.txt && uv pip install -q -r /tmp/req.txt && cd apps/web && npm ci

seed:               ## regenerate the synthetic GigSim data, personas and dev sets
	$(PY) -m gigsim.seed.generate

dev:                ## API + web dev server + in-process MCP servers and GigSim, offline fake models
	(cd apps/web && npm run build) && GIGBID_PROFILE=$${GIGBID_PROFILE:-fake} GIGSIM_START_OFFSET_HOURS=240 ./scripts/dev_single.sh

demo:               ## same as dev on the open profile (needs GROQ_API_KEY)
	(cd apps/web && npm run build) && GIGBID_PROFILE=open GIGSIM_START_OFFSET_HOURS=240 ./scripts/dev_single.sh

compose:            ## the full multi-service stack
	docker compose up --build

test:               ## unit, integration and contract tests
	$(PY) -m pytest -q

e2e:                ## Playwright UI tests (set CHROME_PATH to use a local Chrome)
	cd apps/web && npm run build && PATH=$(CURDIR)/.venv/bin:$$PATH npx playwright test

eval:               ## retrieval, decisions, GigSim reply rate, ablation, A/B test -> evals/results/*.json
	$(PY) -m evals.runners.rag_eval
	$(PY) -m evals.runners.ablation
	$(PY) -m evals.runners.decision_eval --limit 40
	$(PY) -m evals.runners.gigsim_outcomes --per-persona 15
	$(PY) -m evals.runners.ab_test --per-persona 20
	$(PY) -m evals.make_table

smoke:              ## the 30-job CI smoke eval with gates
	$(PY) -m evals.runners.rag_eval --limit 30 --out evals/results/smoke_rag.json
	$(PY) -m evals.runners.decision_eval --limit 10 --out evals/results/smoke_decisions.json
	$(PY) scripts/check_gates.py

lint:
	$(PY) -m ruff check . && cd apps/web && npm run typecheck

check:              ## repository rules (secrets, gigsim unchanged, prompts, README numbers)
	$(PY) scripts/check_repo.py

openapi:            ## regenerate the typed TS client from FastAPI's schema
	$(PY) scripts/export_openapi.py && cd apps/web && npm run gen:api

graphs:             ## render both graphs from code into docs/images
	$(PY) -m agent.graphs.render
