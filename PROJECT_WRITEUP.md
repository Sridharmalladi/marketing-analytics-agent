# Marketing Analytics Agent — Project Writeup

## What problem it solves

Marketing teams sit on a goldmine of data — daily spend, clicks, conversions, and
revenue across every campaign and channel — but the people who most need to act on
that data usually can't write SQL. Every "how's paid social doing this month?" turns
into a Slack message to an analyst, and the answer shows up a day later, if you're
lucky. Dashboards help, but they only answer questions someone thought to build into
them months ago. I built this agent to close that gap: a marketer types a question in
plain English, and within seconds they get back the actual number, the SQL that
produced it, and a short takeaway they can do something with.

I also wanted it to feel less like a query builder and more like having a fast,
knowledgeable analyst on call. The agent knows what ROAS and CAC actually mean before
it starts computing them — it looks up business definitions from a glossary first — and
it ends every answer with something actionable, not just a number to stare at.

## Architecture and tools

The system is built around Claude (`claude-sonnet-4-6`) as the reasoning engine, with a
hand-rolled agentic loop in Python — no LangChain, no framework sitting on top of the
model. When a user asks a question, the loop sends it to Claude along with a set of
tool specs. If the model decides it needs a tool, the loop runs it, feeds the result
back, and lets the model continue. This repeats until the model stops asking for tools
and produces a final answer — a loop I can fully read and reason about in about 80
lines of code.

The agent has four tools: `get_schema` (so the model knows what tables and columns
actually exist before it writes SQL), `query_database` (runs a validated read-only
SELECT against a SQLite database), `define_metric` (looks up the business definition of
a metric like ROAS or CAC before the model computes it), and `get_trend` (generates
time-series aggregations by day, week, or month, optionally broken down by channel or
campaign). A typical "which channel had the best ROAS last quarter?" question plays out
as: `define_metric("ROAS")` → `get_schema()` → `query_database(...)` → answer. The
database is SQLite — zero setup, file-based, easy to hand off. The glossary that backs
`define_metric` uses a `lookup(query) -> list[str]` interface designed to mirror a
vector store, so the current keyword-overlap implementation can be swapped for pgvector
without touching the agent. The service runs as both a CLI for development and a
FastAPI REST endpoint for integration.

## My specific contribution

I decided early on to skip a framework and write the agent loop by hand. The main
reason was that I wanted every model-tool round-trip to be something I could actually
inspect — not a black box I'd have to reverse-engineer when something went wrong. The
piece I'm most satisfied with is the SQL safety layer in `database.py`. Letting an LLM
generate SQL against a live database is a real risk; a confused model could try to
modify or delete data. So I built a validation step that strips trailing semicolons,
checks for stacked statements, and runs a regex over write keywords (INSERT, UPDATE,
DELETE, DROP, ALTER, PRAGMA, and a few others) before any query runs. The prompt also
tells the model to aggregate in SQL rather than pull raw rows, and there's a hard
`MAX_ROWS` cap as a backstop for the cases where it doesn't listen. I also designed the
glossary with a clean interface from the start so that upgrading to dense embeddings
later would be a one-file change, not a rewrite.

## Challenges and how I solved them

The trickiest problems both came from the same root issue: trusting an LLM to generate
SQL against a database it can't directly see. Early on the model would occasionally
reference columns that didn't exist, generating SQL that failed at runtime. The fix was
to give it a `get_schema` tool and explicitly prompt it to check the schema first when
uncertain — that grounded its output in the actual tables rather than what it guessed
from training data.

The SQL injection problem turned out to be subtler than I expected. A naive "does it
start with SELECT?" check isn't enough because you can stack statements:
`SELECT 1; DROP TABLE channels`. I ended up stripping the trailing semicolon, then
checking for any remaining semicolons in the body, then running a regex for write
keywords. Not bulletproof against a determined attacker, but solid against a model that
occasionally gets confused. The last issue was context bloat: the agent would sometimes
pull large raw result sets instead of aggregating in SQL, which burned tokens and made
the answers worse. The system prompt now explicitly tells the model to aggregate in SQL,
and the row cap in `run_select` is a hard backstop for when it doesn't listen. Between
those two, the problem went away in practice.

---

## Interview Questions Around This Project

These are the questions most likely to come up if you walk an interviewer through this
project, with honest answers grounded in the actual code.

---

**Q: Why did you build the agent loop yourself instead of using LangChain or something similar?**

Mostly because I wanted to understand what was actually happening. Frameworks abstract
away the model-tool round-trip, which is convenient until something breaks and you don't
know why. Writing it from scratch — the loop is about 80 lines in `agent.py` — meant I
could read every step. It also made the project easier to explain: there's no "magic,"
just a `while` loop that checks `stop_reason`, runs tools, and appends results to the
message history.

---

**Q: Walk me through exactly what happens when a user asks "which channel had the best ROAS last quarter?"**

1. The question goes into `self.messages` as a user turn.
2. The loop calls `client.messages.create(...)` with the message history and the four tool specs.
3. Claude returns `stop_reason = "tool_use"` and asks to call `define_metric("ROAS")`.
4. The loop runs it. The glossary returns the definition: "revenue / spend. A ROAS of 4 means $4 of revenue for every $1 spent."
5. That result goes back to Claude as a `tool_result` turn.
6. Claude now asks for `get_schema()` to see what tables and columns exist.
7. Schema returned. Claude writes a SELECT that joins `daily_performance`, `campaigns`, and `channels`, groups by channel name, and computes `ROUND(SUM(revenue) / NULLIF(SUM(spend), 0), 2)`.
8. `query_database(sql=...)` runs it through the safety validator first, then SQLite.
9. Rows come back. Claude produces a final text answer with the top channel, its ROAS, and a one-line takeaway.
10. `stop_reason = "end_turn"` — the loop returns the answer.

---

**Q: How does the SQL safety layer work, and what are its limits?**

The validator in `database.py` does three things: strips the trailing semicolon, checks
for any remaining semicolons in the body (which would indicate a stacked statement), and
runs a regex over forbidden keywords — INSERT, UPDATE, DELETE, DROP, ALTER, CREATE,
REPLACE, ATTACH, DETACH, PRAGMA, VACUUM. It also requires the query to start with
SELECT or WITH.

The honest limits: it's not parser-based, so a sufficiently creative payload could
probably get through. But in this system the only "attacker" is the LLM, not a human
trying to exploit an endpoint. For that threat model, it's solid. If I were exposing
this to arbitrary user input on a production system I'd either use SQLite's
`sqlite3_set_authorizer` or move to a read-only database user at the connection level.

---

**Q: How does the glossary work, and why build it with that interface?**

The glossary is a Python dict of term → definition. The `lookup(query)` function
tokenizes the query, tokenizes each term + definition, counts token overlap, boosts
exact acronym matches, and returns the top-k entries. It's essentially BM25 without the
document-frequency weighting.

The interface — `lookup(query) -> list[str]` — was designed to be identical to what
you'd expose over a vector store. Swapping it for pgvector or Pinecone later is a
one-file change: the agent never calls the glossary directly, only through
`define_metric`, which calls `glossary.lookup()`. That was a deliberate design choice:
build the interface you want for the future, implement it cheaply now.

---

**Q: What's MAX_TURNS for, and what happens when you hit it?**

The agent loop has a hard cap of 8 turns (`MAX_TURNS = 8` in `config.py`). This guards
against runaway loops where the model keeps calling tools without ever producing a final
answer — either because the question is unanswerable or because the model gets into a
retry loop. If the cap is hit, the agent returns a fixed error message telling the user
to try narrowing their question. In practice it almost never fires on well-formed
questions; it's mainly a safety valve.

---

**Q: How do sessions work? If I ask a follow-up question, does the agent remember the first?**

Yes — the `Agent` class keeps `self.messages` across calls, so follow-up questions have
the full conversation history. "Which campaign had the worst CAC?" followed by "What was
its spend?" works because the second question goes into the same message list and Claude
can see the prior answer. The session resets when you create a new `Agent` instance.
The FastAPI endpoint keeps one `Agent` per session ID (stored in-memory), so sessions
persist within a server process but not across restarts. For production I'd persist
session history to Redis.

---

**Q: How do you test this without burning API credits every time?**

The unit tests in `tests/test_tools.py` cover SQL validation, schema introspection,
glossary lookup, tool dispatch, and the database layer — all of which run against the
real SQLite database but never call the Anthropic API. The tests import `database`,
`glossary`, and `tools` directly, bypassing the agent. That means `pytest -q` is fast,
cheap, and can run in CI without credentials. The only thing not covered by unit tests
is the end-to-end reasoning quality, which I validated manually by running the CLI with
a set of known-answer questions against the seeded data.

---

**Q: Why SQLite? What would you change if this went to production?**

SQLite was the right call for a self-contained demo: zero setup, single file, easy to
commit or hand off. For production I'd move to Postgres — it handles concurrency
properly, supports a read-only user at the connection level (cleaner than my
keyword-regex validator), and pgvector is already there if I want to upgrade the
glossary to dense embeddings. The agent layer wouldn't need to change at all; only the
connection code in `database.py` would be different.

---

**Q: What would you add if you had another week?**

Three things in priority order. First, a charting tool — `get_trend` returns structured
rows that are just crying out to be rendered as a time-series plot; right now the model
describes the trend in words, which is worse. Second, swap the keyword glossary for
dense embeddings so it can handle paraphrases and synonyms ("return on investment" →
ROAS). Third, structured JSON logging of every tool call so you can trace exactly what
the model did on a given question — right now `--verbose` prints to stdout, which is
fine for development but useless in production.
