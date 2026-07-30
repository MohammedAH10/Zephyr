from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.services.research_loop import record_to_response, run_research_intelligence_loop
from app.services.research_store import research_store

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


class RunIntelligenceRequest(BaseModel):
    source_limit: int = Field(default=5, ge=1, le=20)
    max_documents: int = Field(default=15, ge=1, le=50)


@router.post("/run")
async def run_intelligence(request: RunIntelligenceRequest):
    return await run_research_intelligence_loop(
        source_limit=request.source_limit,
        max_documents=request.max_documents,
    )


@router.get("/recent")
async def recent(limit: int = Query(10, ge=1, le=50)):
    records = research_store.recent(limit=limit)
    return {"results": [record_to_response(record) for record in records]}


@router.get("/important")
async def important(
    limit: int = Query(10, ge=1, le=50),
    min_score: float = Query(0.65, ge=0.0, le=1.0),
):
    records = research_store.important(limit=limit, min_score=min_score)
    return {"results": [record_to_response(record) for record in records]}


@router.get("/search")
async def search(
    q: str = Query(..., min_length=2),
    limit: int = Query(10, ge=1, le=50),
):
    records = research_store.search(query=q, limit=limit)
    return {
        "query": q,
        "results": [record_to_response(record) for record in records],
    }


@router.get("/stats")
async def stats():
    return research_store.stats()
