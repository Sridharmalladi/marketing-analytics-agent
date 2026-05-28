# Interview Questions — Marketing Analytics Agent

Questions most likely to come up when walking through this project, with answers
grounded in the actual code.

---

**Q: Why did you skip a framework and write the agent loop by hand?**

I wanted every step to be readable. Frameworks like LangChain abstract the model-tool
round-trip away, which is convenient until something misbehaves and you have no idea
where to look. Writing it from scratch — the loop is about 80 lines in `agent.py` —
means I can point to exactly what happens at each turn: the message list grows, the
model either asks for a tool or it doesn't, the loop checks `stop_reason` and acts
accordingly. There's no magic. When I demo this to someone, I can walk through the
actual code instead of explaining an abstraction on top of it.

---

**Q: Walk me through what happens when a user asks "which channel had the best ROAS last quarter?"**

The question gets appended to `self.messages` as a user turn. The loop calls
`client.messages.create(...)` with the full message history and the four tool specs.
Claude comes back with `stop_reason = "tool_use"` and asks to call
`define_metric("ROAS")`. The loop runs it — the glossary returns the formula and its
business meaning. That result goes back as a `tool_result` turn. Claude then calls
`get_schema()` to confirm which tables and columns actually exist. With the schema in
hand, it writes a SELECT that joins `daily_performance`, `campaigns`, and `channels`,
groups by channel name, and computes `ROUND(SUM(revenue) / NULLIF(SUM(spend), 0), 2)`.
The loop runs that through the safety validator, then executes it against SQLite. Rows
come back, Claude produces a final text answer with the top channel, its ROAS, and a
one-line takeaway. `stop_reason = "end_turn"` — the answer is returned to the user.
The whole thing usually takes three or four turns.

---

**Q: How does the SQL safety layer work, and what are its real limits?**

The validator in `database.py` does three things in order: strips the trailing
semicolon, checks for any remaining semicolons in the body — because a stacked
statement like `SELECT 1; DROP TABLE channels` would otherwise pass a naive
starts-with-SELECT check — and then runs a regex over forbidden keywords: INSERT,
UPDATE, DELETE, DROP, ALTER, CREATE, REPLACE, ATTACH, DETACH, PRAGMA, VACUUM. The
query also has to start with SELECT or WITH or it gets rejected outright.

The honest limit is that it is regex-based, not parser-based, so a creative enough
payload could technically slip through. In this system the only realistic threat is a
confused model, not someone actively trying to exploit an endpoint — so the current
approach holds up well for that threat model. If I were deploying this in front of
arbitrary external users, I would open the connection as a read-only database user so
write operations fail at the driver level regardless of what SQL reaches it.

---

**Q: How does the glossary work, and why design it with that specific interface?**

The glossary is a Python dict of term to definition. The `lookup(query)` function
tokenizes the query, tokenizes each term and its definition, counts token overlap,
boosts exact acronym matches, and returns the top-k results. It's essentially a
lightweight retrieval pass without the document-frequency weighting you'd get from
BM25.

The interface — `lookup(query) -> list[str]` — was designed deliberately to match what
you would expose over a vector store like pgvector or Pinecone. The agent only ever
touches the glossary through `define_metric`, which calls `glossary.lookup()`. That
means swapping the backend is a one-file change: drop in a dense embedding model and a
vector index, keep the same function signature, and nothing else in the codebase needs
to know. I wanted the interface I would want long-term from day one, implemented cheaply
for now.

---

**Q: What is MAX_TURNS and when does it actually fire?**

`MAX_TURNS = 8` in `config.py` is a hard cap on how many times the loop can iterate
before giving up. It exists to guard against runaway cases where the model keeps calling
tools without converging on a final answer — either because the question is genuinely
unanswerable or because it gets stuck retrying a failed query. If the cap is hit, the
agent returns a message asking the user to try something more specific. In practice it
almost never fires on well-formed questions; it is a safety valve, not a common exit.

---

**Q: If I ask a follow-up question, does the agent remember the previous answer?**

Yes. The `Agent` class keeps `self.messages` alive across calls, so the full
conversation history is passed to Claude on every turn. Something like "which campaign
had the worst CAC?" followed by "what was its total spend?" works correctly because the
second question goes into the same message list and Claude has the prior context. The
session resets when a new `Agent` instance is created.

The FastAPI endpoint manages this by keeping one `Agent` per session ID in a dict. That
works fine in a single process but doesn't survive restarts or scale across workers. For
production I would persist the message history to Redis — the session structure is simple
enough that it's a straightforward migration.

---

**Q: How do you run tests without making live API calls every time?**

The unit tests in `tests/test_tools.py` cover SQL validation, schema introspection,
glossary lookup, tool dispatch, and the database layer — all against the real SQLite
database but with no call to the Anthropic API. They import `database`, `glossary`, and
`tools` directly and bypass the agent entirely. So `pytest -q` is fast, costs nothing,
and can run in CI without any credentials configured.

The one thing unit tests do not cover is end-to-end reasoning quality — whether Claude
actually produces a sensible answer to a real question. I validated that manually by
running the CLI against the seeded dataset with questions where I already knew the
correct answer.

---

**Q: Why SQLite? What changes for production?**

SQLite was the right call for a self-contained demo — zero configuration, single file,
commits alongside the code, easy to hand off. For production I would move to Postgres.
It handles concurrent connections properly, lets you open a read-only connection so
writes fail at the driver level, and pgvector is available the moment I want to upgrade
the glossary to dense embeddings. The agent layer would not change at all — only the
connection code in `database.py` would be different.

---

**Q: What would you add next if you had more time?**

Three things in priority order. First, a charting tool: `get_trend` already returns
structured time-series rows and the model currently has to describe the trend in words,
which is a worse experience than just showing a plot. Second, swap the keyword glossary
for dense embeddings so paraphrases work — "return on investment" should reach ROAS even
though the words don't overlap. Third, structured JSON logging of every tool call and
its result so you can trace exactly what the model did on any given question; the
current `--verbose` flag prints to stdout which is fine locally but not useful in a
deployed service.

---

**Q: How does the agent know which tool to call and in what order? Did you hard-code that logic?**

No — the model decides entirely on its own. I pass Claude the four tool definitions as
JSON schemas, and it reads the descriptions and figures out when and in what order to
use them based on the user's question. I don't hard-code a flow like "always call
define_metric first." The descriptions tell Claude what each tool does and when it is
useful, and the model reasons about the right sequence from there.

That said, the system prompt provides soft guidance: it tells the model to check the
schema before writing SQL if it is uncertain, and to look up a metric definition before
computing one. So there is intentional shaping through the prompt, but the sequencing
itself is the model's decision, not mine.

---

**Q: What did you learn from building this that surprised you?**

Two things. First, the SQL safety problem was more involved than I assumed going in. I
thought a starts-with-SELECT check would be enough and found out quickly it was not —
stacked statements break it immediately. Working through the edge cases forced me to
think more carefully about what "read-only" actually means at the SQL level.

Second, small wording changes in tool descriptions had a noticeable effect on which
tools the model reached for and when. A single word difference in a description field
could change whether Claude called `define_metric` before querying or skipped straight
to SQL. It made me much more deliberate about writing tool descriptions as instructions
to the model rather than documentation for a human reader.
