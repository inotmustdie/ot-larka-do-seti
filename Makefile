VENV = backend/.venv
PY = $(VENV)/bin/python

.PHONY: install build run api ui test demo docker clean

install:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -r backend/requirements.txt
	cd frontend && npm ci

build:
	cd frontend && npm run build

run: build
	cd backend && .venv/bin/uvicorn app.main:app --port 8000

api:
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

ui:
	cd frontend && npm run dev

test:
	cd backend && .venv/bin/python -m pytest -q

demo:
	cd backend && LAREK_DB=data/demo.db .venv/bin/python scripts/demo_play.py

docker:
	docker compose up --build

clean:
	rm -rf backend/data/*.db backend/data/*.db-wal backend/data/*.db-shm
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
