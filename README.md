# Marketing Analytics Agent

A conversational AI agent that lets non-technical marketers ask questions about
campaign and channel performance in plain English — and get back real numbers, the
SQL that produced them, and a short takeaway they can act on.

---

## Why This Exists

Marketing teams generate detailed performance data every day — spend, clicks,
conversions, and revenue across every campaign and channel. The problem is that the
people who most need to act on that data usually can't write SQL. Every "how did paid
social do last month?" becomes a request to an analyst, and by the time the answer
arrives, the window has passed.

This agent closes that gap. You type a question, it figures out which tools to call,
queries the database, and comes back with a precise answer and an actionable takeaway —
no dashboard, no ticket, no wait.

---

## How It Works

```
              ┌──────────────┐    question     ┌──────────────────┐
   user  ───▶ │  CLI / API   │ ─────────────▶  │   Agent loop     │
              └──────────────┘                 │  Claude + tools  │
                     ▲                         └────────┬─────────┘
            answer + │                                  │ tool calls
            takeaway │                                  ▼
                     │                        ┌─────────────────────┐
                     └──────────────────────  │  Tools              │
                                              │  • get_schema       │──▶ SQLite schema
                                              │  • query_database   │──▶ SQLite data
                                              │  • define_metric    │──▶ glossary
                                              │  • get_trend        │──▶ time-series
                                              └─────────────────────┘
```

A typical question like *"which channel had the best ROAS last quarter?"* plays out as:

1. `define_metric("ROAS")` — look up the formula before computing it
2. `get_schema()` — confirm which tables and columns exist
3. `query_database(sql=...)` — run a validated SELECT, get the rows
4. Final answer with the number, context, and a one-line takeaway

The agent loop is written directly in Python (~80 lines in `src/agent.py`) — no
LangChain or abstraction framework. Every step is visible and traceable.

---

## Stack

| Layer        | Choice                        | Reason                                                      |
|--------------|-------------------------------|-------------------------------------------------------------|
| LLM          | Claude `claude-sonnet-4-6`    | Strong tool-use, easy to swap model via env var             |
| Agent loop   | Custom Python (~80 lines)     | Transparent — every round-trip is readable                  |
| Database     | SQLite                        | Zero setup, file-based, great for demos                     |
| Retrieval    | Keyword glossary              | No extra deps; same interface as pgvector if you upgrade    |
| API          | FastAPI + session management  | Clean REST layer with multi-turn conversation support       |
| Interface    | CLI + REST API                | CLI for development, API for integration                    |

---

## Project Structure

```
marketing-analytics-agent/
├── src/
│   ├── agent.py       # Core agent loop — model + tool orchestration
│   ├── tools.py       # Tool implementations and specs sent to Claude
│   ├── database.py    # SQLite layer + SQL safety validator
│   ├── glossary.py    # Metric definitions with vector-store-compatible interface
│   ├── api.py         # FastAPI REST endpoint with session management
│   ├── cli.py         # Interactive and one-shot CLI
│   └── config.py      # Environment config (API key, model, limits)
├── data/
│   └── seed.py        # Generates 90 days of synthetic marketing data
├── tests/
│   └── test_tools.py  # Unit tests — run without an API key
├── .env.example
└── requirements.txt
```

---

## Quickstart

**Requirements:** Python 3.10+ and an [Anthropic API key](https://console.anthropic.com).

```bash
# 1. Clone and install dependencies
git clone https://github.com/Sridharmalladi/marketing-analytics-agent.git
cd marketing-analytics-agent

pip install -r requirements.txt

# 2. Set up your API key
cp .env.example .env
# Open .env and paste your Anthropic API key

# 3. Seed the demo database
#    Generates 90 days of data across 8 campaigns and 5 channels
python data/seed.py

# 4a. Run the interactive CLI
python -m src.cli

# One-shot mode (single question, then exit)
python -m src.cli "Which channel had the best ROAS over the last 90 days?"

# Watch tool calls as they happen
python -m src.cli --verbose

# 4b. Run the REST API
uvicorn src.api:app --reload
```

### API usage

```bash
# Ask a question (creates a new session automatically)
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Which channel had the best ROAS?"}'

# Continue the conversation (pass back the session_id from the response)
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What was its total spend?", "session_id": "your-session-id"}'

# Health check
curl http://localhost:8000/health

# Clear a session
curl -X DELETE http://localhost:8000/session/your-session-id
```

---

## Run the Tests

The test suite covers SQL validation, the database layer, glossary lookup, and tool
dispatch — all without making any API calls.

```bash
pytest -q
```

---

## Questions Worth Trying

```
Which channel had the best ROAS over the last 90 days?
What's our blended CAC, and which campaign is the most expensive to convert on?
Did Spring Sale's revenue actually spike, or did we just spend more?
Rank channels by conversion rate — which one looks underfunded?
How did ROAS trend week over week by channel?
Show me monthly spend vs. revenue — are we scaling efficiently?
What was the click-through rate for Display vs. Paid Social?
Which campaign had the highest average order value?
```

---

## Safety

The agent can only read from the database — writes are impossible by design:

- Every SQL query is validated before execution: must be a single `SELECT` or `WITH`,
  no stacked statements, no write or schema-changing keywords (`INSERT`, `DROP`,
  `ALTER`, `PRAGMA`, etc.)
- Query results are capped at `MAX_ROWS = 200` so a broad SELECT can't flood the
  model's context window
- The agent loop stops at `MAX_TURNS = 8` to prevent runaway tool-call loops

---

## Configuration

All config lives in environment variables (`.env`):

| Variable          | Default               | Description                        |
|-------------------|-----------------------|------------------------------------|
| `ANTHROPIC_API_KEY` | *(required)*        | Your Anthropic API key             |
| `AGENT_MODEL`     | `claude-sonnet-4-6`   | Swap to `claude-opus-4-8` for harder questions |

---

## What's Next

- **Charting** — render `get_trend` output as a time-series plot instead of returning
  raw rows for the model to describe in words
- **Dense embeddings** — swap the keyword glossary for pgvector so paraphrases work
  ("return on investment" → ROAS); the `lookup()` interface is already shaped for this
- **Session persistence** — move the in-memory session store to Redis so the API
  survives restarts and scales across workers
- **Structured logging** — replace the `--verbose` stdout flag with JSON trace logs for
  every tool call, usable in production observability tools

---

## License

MIT
