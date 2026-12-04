"""Compatibility entry point for running the Studio from its checkout."""

from src.kyanos_tryon.webapp import app, main

__all__ = ["app"]


if __name__ == "__main__":
    main()
