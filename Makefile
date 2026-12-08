VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: install test lint seed run
install: ; $(PIP) install -e . -r requirements.txt -r requirements-dev.txt
test:   ; $(PY) -m pytest -q
lint:   ; $(VENV)/bin/ruff check . && $(VENV)/bin/mypy src tools
seed:   ; $(PY) -m planogram.seed
run:    ; $(PY) -m uvicorn planogram.main:app --reload
