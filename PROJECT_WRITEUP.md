# Marketing Analytics Agent

## The Problem — Turning Data Into Answers Without an Analyst in the Loop

The frustration that led me to build this was something I had seen repeatedly: marketing
teams generate a huge amount of performance data every single day — spend, clicks,
conversions, and revenue broken down by campaign and channel — but the people most
responsible for acting on that data usually cannot write SQL. Every question like "how
did paid social do last month?" becomes a Slack message to an analyst, and by the time
the answer arrives, the moment has passed. Dashboards help, but they only surface the
questions someone thought to hardcode into them months earlier. I wanted to build
something that removed that bottleneck — you type a question in plain English, you get
back the actual number, the SQL that produced it, and a short takeaway you can act on,
all within a few seconds and no ticket required.

## Architecture — A Transparent Agent Loop Built From Scratch

The system is built around Claude (`claude-sonnet-4-6`) as the reasoning engine with a
hand-written agentic loop in Python — no LangChain or abstraction layer on top of the
model. I wanted every model-to-tool round-trip to be something I could read and trace
directly, so I wrote the loop myself: it appends the user's question to a running
message list, sends the full history to Claude along with four tool definitions, checks
whether the model is requesting a tool or finishing its answer, and repeats until it
stops. The four tools are `get_schema` so the model checks which tables and columns
actually exist before writing SQL, `query_database` to run a validated read-only SELECT
against SQLite, `define_metric` to retrieve the business definition of a term like ROAS
or CAC before computing it, and `get_trend` to generate time-series aggregations by
day, week, or month with optional breakdowns by channel or campaign. The database is
SQLite — zero setup, single file, easy to share. The glossary behind `define_metric`
sits behind a `lookup(query) -> list[str]` interface shaped deliberately to mirror what
a vector store would expose, so swapping the current keyword-overlap logic for pgvector
later is a one-file change. The service is exposed as both a CLI for development and a
FastAPI REST endpoint for integration.

## My Contribution — Using AI to Architect, Build, and Improve the System

Nothing in this project was hard-coded by hand in the traditional sense. I used AI
tools throughout — to decide the architecture, write the implementation, identify
bottlenecks, and iterate on solutions. My contribution was in the direction and
judgment: knowing what to build, how to frame the problem for the AI, evaluating what
it produced, and pushing on the parts that weren't good enough. Early decisions like
skipping a framework and writing a transparent 80-line loop came from conversations with
AI where I kept asking "what would break if something went wrong here?" and working
through the answers. The SQL safety layer, the glossary interface designed to mirror a
vector store, the row cap on query results — none of those were obvious starting points.
They emerged from using AI to stress-test the design and surface the failure modes
before they became real problems. I also used AI to think through scalability: where
sessions would break down under load, why in-memory state doesn't survive restarts, and
what a Postgres and Redis upgrade path would look like without rewriting the agent. The
skill here was less about writing code line by line and more about knowing what
questions to ask, which answers to trust, and where to push back and iterate.

## Challenges — What Breaks When You Trust a Model With a Live Database

The two hardest problems I ran into both came from the same root cause: trusting a
language model to write SQL against a schema it had never directly seen. Early on, the
model would occasionally reference columns that did not exist, and the resulting runtime
errors gave the user nothing useful. The fix was to give it a `get_schema` tool and
prompt it explicitly to check the schema first when uncertain — that grounded its output
in the actual tables instead of training-data guesses. The SQL injection problem turned
out to be subtler than I expected. I went in assuming a simple starts-with-SELECT check
would be sufficient and quickly found it was not — stacked statements completely defeat
it. I ended up with three layers of validation: strip the trailing semicolon, scan the
body for any remaining semicolons, then run a keyword regex over the rest. The last
issue was context bloat — early versions of the agent would pull large raw result sets
instead of aggregating in SQL, which burned tokens and made the answers worse. Adding
an explicit instruction to aggregate in SQL at the prompt level, and a hard row cap in
`run_select` as a backstop for when the model ignores it, solved the problem cleanly.
