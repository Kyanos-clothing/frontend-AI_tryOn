ifeq ($(OS),Windows_NT)
PYTHON ?= python
VENV ?= .venv-windows
VENV_PYTHON := $(VENV)/Scripts/python.exe
FLUX_VENV ?= .venv-flux-windows
FLUX_VENV_PYTHON := $(FLUX_VENV)/Scripts/python.exe
else
PYTHON ?= python3
VENV ?= .venv
VENV_PYTHON := $(VENV)/bin/python
FLUX_VENV ?= .venv-flux
FLUX_VENV_PYTHON := $(FLUX_VENV)/bin/python
endif

HOST ?= 127.0.0.1
PORT ?= 7860
CLOUDFLARE ?= 0
FLUX_PYTHON = $(if $(ROCM_RUNTIME),$(ROCM_RUNTIME)/bin/python,$(PYTHON))
ifneq ($(OS),Windows_NT)
ROCM_RUNTIME = $(shell rocm runtimes list 2>/dev/null | awk '/^[[:space:]]*install_root:/ { print $$2; exit }')
endif

.PHONY: help install dev dev-cloudflare install-flux dev-flux test lint check

help:
	@echo Kyanos Virtual Try-On Studio
	@echo make install  Create a virtual environment and install dependencies
	@echo make dev      Start the Studio locally
	@echo make dev-cloudflare  Start the Studio with Workers AI
	@echo make install-flux  Install the local FLUX adapter in a separate environment
	@echo make dev-flux      Start the Studio with FLUX enabled
	@echo make test     Run the test suite
	@echo make lint     Run Ruff
	@echo make check    Run lint and tests

install:
	"$(PYTHON)" -m venv "$(VENV)"
	"$(VENV_PYTHON)" -m pip install -e ".[dev]"

dev:
	"$(VENV_PYTHON)" app.py --host "$(HOST)" --port "$(PORT)"

dev-cloudflare:
	"$(VENV_PYTHON)" app.py --cloudflare --host "$(HOST)" --port "$(PORT)"

install-flux:
	"$(FLUX_PYTHON)" scripts/create_flux_env.py "$(FLUX_VENV)"
	"$(FLUX_VENV_PYTHON)" -m pip install -e ".[flux]"

dev-flux:
	"$(FLUX_VENV_PYTHON)" app.py --flux $(if $(filter 1,$(CLOUDFLARE)),--cloudflare) --host "$(HOST)" --port "$(PORT)"

test:
	"$(VENV_PYTHON)" -m pytest

lint:
	"$(VENV_PYTHON)" -m ruff check app.py scripts src tests

check: lint test
