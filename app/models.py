from typing import Literal

from pydantic import BaseModel, Field


ExplainMode = Literal["short", "detailed"]


class ExplainRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=30000)
    language: str | None = Field(default=None, max_length=40)
    mode: ExplainMode = "detailed"
    eli10: bool = False


class ExplainResponse(BaseModel):
    language: str
    explanation: str
    source: Literal["openai", "local", "gemini"]
    notes: list[str] = []
