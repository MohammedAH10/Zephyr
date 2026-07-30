from typing import Any

from pydantic import BaseModel, Field


class ResearchDocument(BaseModel):
    id: str
    source: str
    url: str
    title: str
    author: str = ""
    published_at: str = ""
    content: str
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class IntelligenceRecord(ResearchDocument):
    summary: str = ""
    concepts: list[dict[str, Any]] = Field(default_factory=list)
    importance: dict[str, float] = Field(default_factory=dict)
    overall_score: float = 0.0
    content_hash: str = ""
    created_at: str = ""
    updated_at: str = ""
