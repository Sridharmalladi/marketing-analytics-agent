import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# swap to opus if you need harder reasoning; sonnet is fine for most questions
MODEL = os.getenv("AGENT_MODEL", "claude-sonnet-4-6")

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "marketing.db"

READ_ONLY = True

MAX_ROWS = 200  # cap results so a broad SELECT doesn't flood the model context
MAX_TURNS = 8
