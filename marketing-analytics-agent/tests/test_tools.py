# tests for the non-LLM parts: SQL validation, db layer, glossary, tool dispatch
# these run without an API key — the agent loop itself needs a real key

import pytest

from src import database, glossary, tools


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "select * from channels",
    "WITH t AS (SELECT 1) SELECT * FROM t",
])
def test_safe_selects_pass(sql):
    ok, _ = database.is_safe_select(sql)
    assert ok


@pytest.mark.parametrize("sql", [
    "DROP TABLE channels",
    "DELETE FROM campaigns",
    "SELECT 1; DROP TABLE channels",
    "UPDATE channels SET name='x'",
    "INSERT INTO channels VALUES (99,'x')",
])
def test_unsafe_statements_blocked(sql):
    ok, reason = database.is_safe_select(sql)
    assert not ok
    assert reason


def test_schema_lists_core_tables():
    schema = database.describe_schema()
    for table in ("channels", "campaigns", "daily_performance"):
        assert table in schema


def test_query_returns_rows():
    result = database.run_select("SELECT COUNT(*) AS n FROM channels")
    assert "error" not in result
    assert result["rows"][0]["n"] == 5


def test_blocked_query_returns_error():
    result = database.run_select("DELETE FROM channels")
    assert "error" in result


def test_glossary_exact_match():
    hits = glossary.lookup("what is ROAS?")
    assert any(h.startswith("ROAS") for h in hits)


def test_glossary_unknown_term():
    assert glossary.lookup("xyzzy not a metric") == []


def test_run_tool_unknown_name():
    out = tools.run_tool("does_not_exist", {})
    assert "error" in out


def test_run_tool_define_metric():
    out = tools.run_tool("define_metric", {"term": "CAC"})
    assert out["definitions"]
