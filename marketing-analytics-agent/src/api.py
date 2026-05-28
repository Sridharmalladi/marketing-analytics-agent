"""
REST API wrapper around the agent.

  uvicorn src.api:app --reload

  POST /ask            { "question": "...", "session_id": "..." }
  DELETE /session/{id} clears the conversation history for that session
  GET  /health         liveness check
"""

import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .agent import Agent

app = FastAPI(title="Marketing Analytics Agent", version="0.1.0")

# One Agent instance per session so follow-up questions have conversation history.
# Fine for a single-process demo; swap for Redis if you need to scale or survive restarts.
_sessions: dict[str, Agent] = {}


class AskRequest(BaseModel):
    question: str
    session_id: str | None = None  # omit to start a new session
    verbose: bool = False


class AskResponse(BaseModel):
    answer: str
    session_id: str  # echo back so the client can continue the conversation


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "active_sessions": len(_sessions)}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    sid = req.session_id or str(uuid.uuid4())
    if sid not in _sessions:
        try:
            _sessions[sid] = Agent()
        except RuntimeError as e:
            raise HTTPException(status_code=503, detail=str(e))
    answer = _sessions[sid].ask(req.question, verbose=req.verbose)
    return AskResponse(answer=answer, session_id=sid)


@app.delete("/session/{session_id}")
def clear_session(session_id: str) -> dict:
    _sessions.pop(session_id, None)
    return {"cleared": session_id}
