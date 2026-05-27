from typing import Any

from . import database, glossary

_METRIC_SQL: dict[str, str] = {
    "spend":       "SUM(dp.spend)",
    "revenue":     "SUM(dp.revenue)",
    "clicks":      "SUM(dp.clicks)",
    "impressions": "SUM(dp.impressions)",
    "conversions": "SUM(dp.conversions)",
    "roas":        "ROUND(SUM(dp.revenue) / NULLIF(SUM(dp.spend), 0), 2)",
    "cac":         "ROUND(SUM(dp.spend) / NULLIF(SUM(dp.conversions), 0), 2)",
    "ctr":         "ROUND(CAST(SUM(dp.clicks) AS REAL) / NULLIF(SUM(dp.impressions), 0), 4)",
    "cvr":         "ROUND(CAST(SUM(dp.conversions) AS REAL) / NULLIF(SUM(dp.clicks), 0), 4)",
}

_GRANULARITY_SQL: dict[str, str] = {
    "day":   "dp.date",
    "week":  "strftime('%Y-W%W', dp.date)",
    "month": "strftime('%Y-%m', dp.date)",
}


def query_database(sql: str) -> dict[str, Any]:
    return database.run_select(sql)


def get_schema() -> dict[str, Any]:
    return {"schema": database.describe_schema()}


def define_metric(term: str) -> dict[str, Any]:
    hits = glossary.lookup(term)
    return {"definitions": hits or ["No glossary entry found."]}


def get_trend(
    metric: str,
    granularity: str = "week",
    dimension: str | None = None,
) -> dict[str, Any]:
    """Return a time-series of any marketing metric, optionally split by channel or campaign."""
    metric_expr = _METRIC_SQL.get(metric.lower())
    if metric_expr is None:
        return {"error": f"Unknown metric '{metric}'. Choose from: {', '.join(_METRIC_SQL)}"}

    date_expr = _GRANULARITY_SQL.get(granularity)
    if date_expr is None:
        return {"error": "granularity must be 'day', 'week', or 'month'"}

    if dimension == "channel":
        select  = f"ch.name AS dimension, {date_expr} AS period, {metric_expr} AS value"
        joins   = ("JOIN campaigns c ON dp.campaign_id = c.campaign_id "
                   "JOIN channels ch ON c.channel_id = ch.channel_id")
        group   = "ch.name, period"
    elif dimension == "campaign":
        select  = f"c.name AS dimension, {date_expr} AS period, {metric_expr} AS value"
        joins   = "JOIN campaigns c ON dp.campaign_id = c.campaign_id"
        group   = "c.name, period"
    elif dimension is None:
        select  = f"{date_expr} AS period, {metric_expr} AS value"
        joins   = ""
        group   = "period"
    else:
        return {"error": "dimension must be 'channel', 'campaign', or omitted"}

    sql = (
        f"SELECT {select} "
        f"FROM daily_performance dp {joins} "
        f"GROUP BY {group} ORDER BY period"
    )
    return database.run_select(sql)


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "get_schema",
        "description": (
            "Return the database schema (tables and columns). Call this first "
            "if you're not sure which tables or columns exist."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "query_database",
        "description": (
            "Run a read-only SELECT against the marketing database and return rows. "
            "Use SQLite syntax. Aggregate in SQL where possible. Never modify data."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "A single SQLite SELECT statement.",
                }
            },
            "required": ["sql"],
        },
    },
    {
        "name": "define_metric",
        "description": (
            "Look up the business definition of a marketing metric "
            "(e.g. ROAS, CAC, CTR) before computing or explaining it."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "term": {
                    "type": "string",
                    "description": "The metric name or phrase to look up.",
                }
            },
            "required": ["term"],
        },
    },
    {
        "name": "get_trend",
        "description": (
            "Aggregate a marketing metric over time to show trends. "
            "Use this for 'how did X trend', 'week over week', 'month over month' questions. "
            "Supports optional breakdown by channel or campaign. "
            "Available metrics: spend, revenue, clicks, impressions, conversions, roas, cac, ctr, cvr."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {
                    "type": "string",
                    "description": (
                        "The metric to trend. One of: spend, revenue, clicks, "
                        "impressions, conversions, roas, cac, ctr, cvr."
                    ),
                },
                "granularity": {
                    "type": "string",
                    "enum": ["day", "week", "month"],
                    "description": "Time bucket size. Default: week.",
                },
                "dimension": {
                    "type": "string",
                    "enum": ["channel", "campaign"],
                    "description": "Optional breakdown. Omit for blended totals.",
                },
            },
            "required": ["metric"],
        },
    },
]

TOOL_IMPL = {
    "get_schema": get_schema,
    "query_database": query_database,
    "define_metric": define_metric,
    "get_trend": get_trend,
}


def run_tool(name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
    impl = TOOL_IMPL.get(name)
    if impl is None:
        return {"error": f"Unknown tool: {name}"}
    try:
        return impl(**tool_input)
    except TypeError as e:
        return {"error": f"Bad arguments for {name}: {e}"}
