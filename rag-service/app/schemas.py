from typing import Literal

from pydantic import BaseModel, Field


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1500)


class QueryRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=3000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=8)
    top_k: int = Field(default=5, ge=1, le=10)


class SourceReference(BaseModel):
    source: str = Field(min_length=1, max_length=255)
    page: int | None = Field(default=None, ge=1)


class QueryResponse(BaseModel):
    status: Literal["answered", "insufficient"]
    answer: str = Field(max_length=10000)
    sources: list[SourceReference] = Field(default_factory=list, max_length=10)


class IndexResponse(BaseModel):
    status: Literal["indexed"]
    index: str
    documents: int = Field(ge=1)
    chunks: int = Field(ge=1)
