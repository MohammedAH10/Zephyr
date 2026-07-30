from typing import Any

from app.models.research import IntelligenceRecord
from app.services.collectors import collect_research_documents, content_hash
from app.services.research_agents import analyze_document
from app.services.research_store import research_store


async def run_research_intelligence_loop(
    source_limit: int = 5,
    max_documents: int = 15,
) -> dict[str, Any]:
    documents = await collect_research_documents(source_limit=source_limit)
    documents = documents[:max_documents]

    processed = 0
    skipped_duplicates = 0
    failed = 0
    errors: list[dict[str, str]] = []

    for document in documents:
        doc_hash = content_hash(document)
        if research_store.has_hash(doc_hash):
            skipped_duplicates += 1
            continue

        try:
            analysis = await analyze_document(document)
            research_store.upsert_processed(
                document=document,
                content_hash=doc_hash,
                summary=analysis["summary"],
                concepts=analysis["concepts"],
                importance=analysis["importance"],
            )
            processed += 1
        except Exception as exc:
            failed += 1
            errors.append({"title": document.title, "error": str(exc)})

    return {
        "collected": len(documents),
        "processed": processed,
        "skipped_duplicates": skipped_duplicates,
        "failed": failed,
        "errors": errors[:5],
        "store": research_store.stats(),
    }


def record_to_response(record: IntelligenceRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "source": record.source,
        "url": record.url,
        "title": record.title,
        "author": record.author,
        "published_at": record.published_at,
        "tags": record.tags,
        "summary": record.summary,
        "concepts": record.concepts,
        "importance": record.importance,
        "overall_score": record.overall_score,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def format_intelligence_context(records: list[IntelligenceRecord]) -> str:
    if not records:
        return ""

    blocks = []
    for index, record in enumerate(records, start=1):
        concept_text = ", ".join(
            [
                f"{concept.get('name', '')} ({concept.get('type', 'concept')})"
                for concept in record.concepts[:8]
            ]
        )
        blocks.append(
            "\n".join(
                [
                    f"[{index}] {record.title}",
                    f"Source: {record.source}",
                    f"URL: {record.url}",
                    f"Published: {record.published_at}",
                    f"Tags: {', '.join(record.tags)}",
                    f"Overall score: {record.overall_score}",
                    f"Concepts: {concept_text}",
                    f"Summary: {record.summary}",
                ]
            )
        )

    return "\n\n".join(blocks)
