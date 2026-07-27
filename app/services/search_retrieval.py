from app.services.embeddings import embed_texts
from app.services.vector_store import vector_store


def search_research(
    query: str,
    limit: int = 5,
    category: str | None = None,
) -> list[dict]:
    vector = embed_texts([query])[0]
    return vector_store.search(vector=vector, limit=limit, category=category)


def format_research_context(results: list[dict]) -> str:
    if not results:
        return ""

    blocks = []

    for index, item in enumerate(results, start=1):
        repos = item.get("code_repos") or []
        repo_text = "\n".join(
            [
                f"- {repo.get('url', '')} "
                f"framework={repo.get('framework', '')} "
                f"official={repo.get('is_official', False)}"
                for repo in repos
            ]
        )

        blocks.append(
            "\n".join(
                [
                    f"[{index}] {item.get('title', '')}",
                    f"Paper URL: {item.get('paper_url', '')}",
                    f"Published: {item.get('published_date', '')}",
                    f"Categories: {item.get('categories', '')}",
                    f"Tasks: {item.get('tasks', '')}",
                    f"Methods: {item.get('methods', '')}",
                    f"Chunk type: {item.get('chunk_type', '')}",
                    f"Content: {item.get('text', '')}",
                    f"Code repositories:\n{repo_text}" if repo_text else "Code repositories: none indexed",
                ]
            )
        )

    return "\n\n".join(blocks)
