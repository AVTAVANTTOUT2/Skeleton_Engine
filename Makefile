.PHONY: dev test lint typecheck security frontend-test frontend-build build install uninstall app clean

PYTHON := .venv/bin/python
GESTURE := .venv/bin/gesture-command

dev:
	$(GESTURE) daemon

test: lint typecheck frontend-test frontend-build
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff format --check src tests
	$(PYTHON) -m ruff check src tests

typecheck:
	$(PYTHON) -m mypy src/gesture_command

security:
	$(PYTHON) -m bandit -q -r src/gesture_command

frontend-test:
	npm --prefix frontend test

frontend-build:
	npm --prefix frontend run build

build: frontend-build
	$(PYTHON) -m build

install:
	./install.sh

uninstall:
	./uninstall.sh

app:
	$(PYTHON) scripts/build_app.py

clean:
	rm -rf build dist
