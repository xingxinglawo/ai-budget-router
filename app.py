"""Loopback API for the synthetic AI usage ledger."""
from functools import lru_cache
from os import getenv
from typing import Literal
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from gateway import Gateway, RequestConflict

app = FastAPI(title="AI 请求预算控制台")
Team = Literal["support", "design"]


class Usage(BaseModel):
    team: Team
    request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,47}$")
    capability: Literal["chat", "reason"] = "chat"
    input_tokens: int = Field(strict=True, ge=1, le=100_000)
    max_output_tokens: int = Field(strict=True, ge=1, le=100_000)
    scenario: Literal["normal", "primary_unavailable", "all_unavailable"] = "normal"


@lru_cache(maxsize=1)
def ledger_for(path):
    return Gateway(path)


def gateway():
    return ledger_for(getenv("GATEWAY_DB", "gateway.sqlite"))


@app.post("/requests")
def submit(request: Usage, response: Response):
    try:
        result = gateway().submit(request.team, request.request_id, request.model_dump(exclude={"team", "request_id"}))
    except RequestConflict as error:
        raise HTTPException(409, str(error)) from error
    response.status_code = {"reserved": 202, "denied_budget": 429, "provider_unavailable": 503}.get(result["status"], 200)
    return result


@app.get("/teams/{team}/ledger")
def read_ledger(team: Team):
    return gateway().ledger(team)
