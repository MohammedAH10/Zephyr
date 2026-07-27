from app.services.embeddings import embed_texts
from app.services.paperswithcode import fetch_paperswithcode_papers
from app.services.vector_store import vector_store


def _paper_chunks(paper: dict) -> list[dict]:
    paper_id = paper.get("paper_id") or paper.get("title", "unknown")
    title = paper.get("title", "")
    abstract = paper.get("abstract", "")
    tasks = paper.get("tasks", [])
    categories = paper.get("categories", [])
    methods = paper.get("methods", [])
    code_repos = paper.get("code_repos", [])

    chunks = []

    metadata_text = "\n".join(
        [
            f"Title: {title}",
            f"Published: {paper.get('published_date', '')}",
            f"Categories: {', '.join(categories)}",
            f"Tasks: {', '.join(tasks)}",
            f"Methods: {', '.join(methods)}",
            f"Abstract: {abstract}",
        ]
    ).strip()

    if metadata_text:
        chunks.append(
            {
                "id": f"pwc:{paper_id}:metadata",
                "text": metadata_text,
                "paper_id": paper_id,
                "title": title,
                "paper_url": paper.get("paper_url", ""),
                "published_date": paper.get("published_date", ""),
                "categories": categories,
                "tasks": tasks,
                "methods": methods,
                "code_repos": code_repos,
                "chunk_type": "metadata",
                "source": "paperswithcode",
            }
        )

    if code_repos:
        repo_lines = []
        for repo in code_repos:
            repo_lines.append(
                "Repository: "
                f"{repo.get('url', '')}. "
                f"Framework: {repo.get('framework', '')}. "
                f"Stars: {repo.get('stars', 0)}. "
                f"Official: {repo.get('is_official', False)}."
            )

        implementation_text = "\n".join(
            [
                f"Implementation links for paper: {title}",
                f"Tasks: {', '.join(tasks)}",
                f"Methods: {', '.join(methods)}",
                *repo_lines,
            ]
        ).strip()

        chunks.append(
            {
                "id": f"pwc:{paper_id}:implementation",
                "text": implementation_text,
                "paper_id": paper_id,
                "title": title,
                "paper_url": paper.get("paper_url", ""),
                "published_date": paper.get("published_date", ""),
                "categories": categories,
                "tasks": tasks,
                "methods": methods,
                "code_repos": code_repos,
                "chunk_type": "implementation",
                "source": "paperswithcode",
            }
        )

    return chunks


async def ingest_paperswithcode(
    limit: int = 10,
    query: str | None = None,
) -> dict:
    papers = await fetch_paperswithcode_papers(limit=limit, query=query)

    chunks = []
    for paper in papers:
        chunks.extend(_paper_chunks(paper))

    vectors = embed_texts([chunk["text"] for chunk in chunks])

    rows = []
    for chunk, vector in zip(chunks, vectors):
        rows.append({**chunk, "vector": vector})

    stored = vector_store.upsert(rows)

    return {
        "papers_fetched": len(papers),
        "chunks_stored": stored,
    }
