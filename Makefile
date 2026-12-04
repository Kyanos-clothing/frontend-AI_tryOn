ifeq ($(OS),Windows_NT)
PYTHON ?= python
VENV ?= .venv-windows
VENV_PYTHON := $(VENV)/Scripts/python.exe
else
PYTHON ?= python3
VENV ?= .venv
VENV_PYTHON := $(VENV)/bin/python
endif

HOST ?= 127.0.0.1
PORT ?= 7860

.PHONY: help install dev test lint check

help:
	@echo Kyanos Virtual Try-On Studio
	@echo make install  Create a virtual environment and install dependencies
	@echo make dev      Start the Studio locally
	@echo make test     Run the test suite
	@echo make lint     Run Ruff
	@echo make check    Run lint and tests

install:
	"$(PYTHON)" -m venv "$(VENV)"
	"$(VENV_PYTHON)" -m pip install -e ".[dev]"

dev:
	"$(VENV_PYTHON)" app.py --host "$(HOST)" --port "$(PORT)"

test:
	"$(VENV_PYTHON)" -m pytest

lint:
	"$(VENV_PYTHON)" -m ruff check app.py src tests

check: lint test
