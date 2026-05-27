"""
FastAPI service layer for the marketing analytics agent.

Run:  uvicorn src.api:app --reload

Endpoints:
  POST /ask                 — send a question, get an answer (sessions persist context)
  DELETE /session/{id}      — clear a session's conversation history
  GET  /health              — liveness check
"""

import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .agent import Agent

app = FastAPI(title="Marketing Analytics Agent", version="0.1.0")

# In-memory session store — each session_id maps to an Agent with its own history.
# Swap for Redis / a DB-backed store for multi-process deployments.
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
