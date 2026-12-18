"""Database connection shared by the accounts preview launcher and Django."""

import os
from collections.abc import Mapping
from pathlib import Path
from pwd import getpwuid

from dotenv import dotenv_values


def database_settings(backend: Path, options: Mapping[str, str | None]) -> dict[str, str]:
    preview = backend / ".storefront-preview" / "accounts"
    host = backend / (options.get("ACCOUNTS_PREVIEW_DB_HOST") or ".storefront-preview/accounts")
    name = options.get("ACCOUNTS_PREVIEW_DB_NAME") or "rentiva_accounts_preview"
    if (
        name != "rentiva_accounts_preview"
        or host.resolve() != preview
        or preview.is_symlink()
        or preview.parent.is_symlink()
    ):
        raise ValueError("The accounts preview requires its isolated database and local socket.")
    port = options.get("ACCOUNTS_PREVIEW_DB_PORT") or "55438"
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("ACCOUNTS_PREVIEW_DB_PORT must be a valid PostgreSQL port.")
    user = options.get("ACCOUNTS_PREVIEW_DB_USER") or getpwuid(os.getuid()).pw_name
    if not user.isprintable():
        raise ValueError("ACCOUNTS_PREVIEW_DB_USER must be a single PostgreSQL role name.")
    return {
        "DB_NAME": name,
        "DB_USER": user,
        "DB_PASSWORD": "",
        "DB_HOST": str(preview),
        "DB_PORT": port,
    }


if __name__ == "__main__":
    backend = Path(__file__).resolve().parent.parent
    config = database_settings(backend, dotenv_values(backend / ".env", interpolate=False))
    for key in ("DB_NAME", "DB_USER", "DB_HOST", "DB_PORT"):
        print(config[key])
