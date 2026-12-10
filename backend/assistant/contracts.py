from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Turn(StrictModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class ChatRequest(StrictModel):
    message: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "bn"]
    consent: Literal[True]
    context: list[Turn] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def bounded_context(self):
        if sum(len(t.text) for t in self.context) > 6000:
            raise ValueError("context too long")
        return self


class Draft(StrictModel):
    answer: str = Field(min_length=1, max_length=2000)
    chunk_ids: list[str] = Field(max_length=6)
    sufficient: bool


class Review(StrictModel):
    safe_and_grounded: bool


class Source(StrictModel):
    document_id: str
    chunk_ids: list[str]
    title: str
    url: str
    publisher: str
    published: str | None = None
    updated: str | None
    retrieved: str
    language: str
    age_group: str


class ChatResponse(StrictModel):
    answer: str
    sources: list[Source] = Field(default_factory=list)
    status: Literal["answered", "insufficient_evidence", "unavailable"]
    request_id: str
