import json
from typing import Any

import anthropic

from . import config, tools

SYSTEM_PROMPT = """\
You are a marketing analytics assistant. Answer questions about campaign and channel
performance by querying a SQLite database through the provided tools.

Guidelines:
- Check the schema first if you're unsure which columns exist.
- Do aggregation in SQL (SUM, AVG, GROUP BY) rather than pulling raw rows.
- When a question involves a metric like ROAS or CAC, call define_metric first
  so you're using the right formula.
- Money is in USD. Be precise with numbers, state the time range, and flag any
  assumptions you made.
- End with a short takeaway the marketer can actually act on. Don't invent numbers.
"""


class Agent:
    def __init__(self) -> None:
        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError(
                "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
            )
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        # keep conversation history so follow-up questions have context
        self.messages: list[dict[str, Any]] = []

    def ask(self, question: str, verbose: bool = False) -> str:
        self.messages.append({"role": "user", "content": question})

        for _ in range(config.MAX_TURNS):
            response = self.client.messages.create(
                model=config.MODEL,
                max_tokens=1500,
                system=SYSTEM_PROMPT,
                tools=tools.TOOL_SPECS,
                messages=self.messages,
            )

            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                return _text_of(response.content)

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if verbose:
                    print(f"  [tool] {block.name}({json.dumps(block.input)})")
                result = tools.run_tool(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result, default=str),
                })

            self.messages.append({"role": "user", "content": tool_results})

        return "Couldn't finish in the allowed number of steps — try narrowing the question."


def _text_of(content: list[Any]) -> str:
    return "\n".join(b.text for b in content if getattr(b, "type", None) == "text").strip()
