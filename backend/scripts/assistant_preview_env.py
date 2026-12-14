"""Load only the selected provider secret for the storefront preview."""

import os
import sys
from pathlib import Path

from dotenv import dotenv_values


def main():
    backend = Path(__file__).resolve().parents[1]
    provider, *command = sys.argv[1:]
    name = {"claude": "ANTHROPIC_API_KEY", "groq": "GROQ_API_KEY"}[provider]
    key = dotenv_values(backend / ".env", interpolate=False).get(name)
    if not key or not key.strip():
        sys.exit(f"Set {name} in backend/.env before starting the {provider} preview.")
    os.environ[name] = key.strip()
    os.execv(sys.executable, [sys.executable, *command])


if __name__ == "__main__":
    main()
