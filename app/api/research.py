from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.services.ingestion import ingest_paperswithcode
from app.services.research_retrieval import search_research
from app.services.vector_store import vector_store

router = APIRouter(prefix="/research", tags=["research"])


class IngestRequest(BaseModel):
    limit: int = 10
    query: str | None = None


@router.post("/ingest")
async def ingest(request: IngestRequest):
    return await ingest_paperswithcode(
        limit=request.limit,
        query=request.query,
    )


@router.get("/search")
async def search(
    q: str = Query(...),
    limit: int = Query(5, ge=1, le=20),
    category: str | None = None,
):
    return {
        "query": q,
        "results": search_research(q, limit=limit, category=category),
    }


@router.get("/categories")
async def categories():
    return {"categories": vector_store.categories()}
