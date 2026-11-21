set -eu
.venv/bin/python - <<'PY_DROP'
import os
import re
from dotenv import dotenv_values
import psycopg
from psycopg import sql

values = dotenv_values(".env")
name = os.environ["DB_NAME"]
host = values.get("DB_HOST") or ""
if (not re.fullmatch(r"rentiva_s12_manual_[0-9a-f]{12}", name)
        or values.get("DB_NAME") != "rentiva_db"
        or host not in ("", "localhost", "127.0.0.1")):
    raise SystemExit("Refusing to remove a database outside this local manual fixture.")
with psycopg.connect(dbname="postgres", user=values["DB_USER"],
        password=values.get("DB_PASSWORD", ""), host=host,
        port=values.get("DB_PORT") or "5432", connect_timeout=2,
        autocommit=True) as connection:
    connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
print("Removed disposable database:", name)
PY_DROP
unset DB_NAME
