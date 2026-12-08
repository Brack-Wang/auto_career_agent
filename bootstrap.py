#!/usr/bin/env python3
"""Compatibility entry point; delegates to career.py."""
from career_agent.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
