# Multilingual Messenger — common tasks.  Windows without make: run the command after each target.
PY ?= python

.PHONY: help install check run demo test lint

help:
	@echo "install   pip install -r requirements.txt"
	@echo "check     pre-flight: config, Entra token, one Translator call, one TTS call"
	@echo "run       start the app on http://HOST:PORT (Azure backend)"
	@echo "demo      start the app with the offline backend (no Azure)"
	@echo "test      unit tests (no Azure access needed)"

install:
	$(PY) -m pip install -r requirements.txt

check:
	$(PY) scripts/check_setup.py

run:
	PYTHONPATH=src $(PY) -m messenger

demo:
	BACKEND=fake PYTHONPATH=src $(PY) -m messenger

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src scripts tests
