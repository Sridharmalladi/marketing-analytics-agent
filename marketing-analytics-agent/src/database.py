import re
import sqlite3
from typing import Any

from . import config


def _connect() -> sqlite3.Connection:
    if not config.DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found at {config.DB_PATH}. "
            "Run `python data/seed.py` first."
        )
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def describe_schema() -> str:
    """Pull the table/column layout from SQLite and return it as plain text."""
    conn = _connect()
    try:
        tables = [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        lines = []
        for t in tables:
            cols = conn.execute(f"PRAGMA table_info({t})").fetchall()
            col_str = ", ".join(f"{c['name']} {c['type']}" for c in cols)
            lines.append(f"TABLE {t}({col_str})")
        return "\n".join(lines)
    finally:
        conn.close()


# Anything that isn't a plain read gets rejected before it touches the database.
# The semicolon check has to come before the keyword regex — stacked statements
# like "SELECT 1; DROP TABLE channels" would otherwise pass a naive starts-with check.
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum)\b",
    re.IGNORECASE,
)


def is_safe_select(sql: str) -> tuple[bool, str]:
    stripped = sql.strip().rstrip(";").strip()
    if ";" in stripped:
        return False, "Only one statement at a time."
    if not stripped.lower().startswith(("select", "with")):
        return False, "Only SELECT or WITH queries are allowed."
    if _FORBIDDEN.search(stripped):
        return False, "Query contains a write or schema-changing keyword."
    return True, ""


def run_select(sql: str) -> dict[str, Any]:
    if config.READ_ONLY:
        ok, reason = is_safe_select(sql)
        if not ok:
            return {"error": reason, "rows": [], "sql": sql}

    conn = _connect()
    try:
        cur = conn.execute(sql)
        rows = [dict(r) for r in cur.fetchmany(config.MAX_ROWS)]
        truncated = len(cur.fetchmany(1)) > 0
        return {
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
            "sql": sql,
        }
    except sqlite3.Error as e:
        return {"error": f"SQL error: {e}", "rows": [], "sql": sql}
    finally:
        conn.close()
