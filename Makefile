ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif

HOST ?= 127.0.0.1
PORT ?= 7860

.PHONY: help install dev test lint check

help:
	@echo Kyanos Virtual Try-On Studio
	@echo make install  Install the Studio and development dependencies
	@echo make dev      Start the Studio locally
	@echo make test     Run the test suite
	@echo make lint     Run Ruff
	@echo make check    Run lint and tests

install:
	"$(PYTHON)" -m pip install -e ".[dev]"

dev:
	"$(PYTHON)" app.py --host "$(HOST)" --port "$(PORT)"

test:
	"$(PYTHON)" -m pytest

lint:
	"$(PYTHON)" -m ruff check app.py src tests

check: lint test
