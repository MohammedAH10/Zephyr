import asyncio
from typing import Any

import httpx

from app.core.config import settings


def _value(obj: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = obj.get(key)
        if value not in (None, ""):
            return value
    return default


async def _get_json(client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None,) -> dict[str, Any]:
    response = await client.get(path, params=params)
    response.raise_for_status()
    return response.json()


async def _get_paginated(client: httpx.AsyncClient, path: str, limit: int = 20,) -> list[dict[str, Any]]:
    data = await _get_json(
        client,
        path,
        params={"page": 1, "items_per_page": min(limit, 50)},
    )
    return data.get("results", [])[:limit]


def _repo_url(repo: dict[str, Any]) -> str:
    url = _value(repo, "url", "repository_url", "github_url")
    if url:
        return url

    owner = _value(repo, "owner")
    name = _value(repo, "name")
    if owner and name:
        return f"https://github.com/{owner}/{name}"

    return ""


def _paper_url(paper: dict[str, Any]) -> str:
    url = _value(paper, "url", "paper_url")
    if url:
        return url

    paper_id = _value(paper, "id")
    if paper_id:
        return f"https://paperswithcode.com/paper/{paper_id}"

    return ""


def _extract_category_from_task(task: dict[str, Any]) -> str:
    area = task.get("area")
    if isinstance(area, dict):
        return _value(area, "name", "full_name")

    return _value(task, "area", "area_name")


async def fetch_paperswithcode_papers(limit: int = 10, query: str | None = None,) -> list[dict[str, Any]]:
    timeout = httpx.Timeout(40.0)

    async with httpx.AsyncClient(
        base_url=settings.pwc_api_base_url,
        timeout=timeout,
        follow_redirects=True,
    ) as client:
        params: dict[str, Any] = {
            "page": 1,
            "items_per_page": min(limit, 50),
        }
        if query:
            params["q"] = query

        try:
            params["ordering"] = "-published"
            data = await _get_json(client, "/papers/", params=params)
        except Exception:
            params.pop("ordering", None)
            data = await _get_json(client, "/papers/", params=params)

        papers = data.get("results", [])[:limit]

        enriched = await asyncio.gather(
            *[_enrich_paper(client, paper) for paper in papers],
            return_exceptions=True,
        )

        output = []
        for item in enriched:
            if isinstance(item, Exception):
                continue
            output.append(item)

        return output


async def _enrich_paper(client: httpx.AsyncClient, paper: dict[str, Any],) -> dict[str, Any]:
    paper_id = _value(paper, "id")
    tasks: list[dict[str, Any]] = []
    methods: list[dict[str, Any]] = []
    repos: list[dict[str, Any]] = []

    if paper_id:
        results = await asyncio.gather(
            _get_paginated(client, f"/papers/{paper_id}/tasks/", limit=20),
            _get_paginated(client, f"/papers/{paper_id}/methods/", limit=20),
            _get_paginated(client, f"/papers/{paper_id}/repositories/", limit=20),
            return_exceptions=True,
        )

        if not isinstance(results[0], Exception):
            tasks = results[0]
        if not isinstance(results[1], Exception):
            methods = results[1]
        if not isinstance(results[2], Exception):
            repos = results[2]

    task_names = sorted(
        {
            _value(task, "name", "full_name")
            for task in tasks
            if _value(task, "name", "full_name")
        }
    )

    categories = sorted(
        {
            _extract_category_from_task(task)
            for task in tasks
            if _extract_category_from_task(task)
        }
    )

    method_names = sorted(
        {
            _value(method, "name", "full_name")
            for method in methods
            if _value(method, "name", "full_name")
        }
    )

    code_repos = []
    for repo in repos:
        url = _repo_url(repo)
        if not url:
            continue

        code_repos.append(
            {
                "url": url,
                "owner": _value(repo, "owner"),
                "name": _value(repo, "name"),
                "framework": _value(repo, "framework"),
                "stars": _value(repo, "stars", default=0),
                "is_official": bool(_value(repo, "is_official", default=False)),
            }
        )

    return {
        "paper_id": paper_id,
        "title": _value(paper, "title"),
        "abstract": _value(paper, "abstract"),
        "paper_url": _paper_url(paper),
        "arxiv_id": _value(paper, "arxiv_id"),
        "published_date": _value(paper, "published", "published_date", "date"),
        "categories": categories,
        "tasks": task_names,
        "methods": method_names,
        "code_repos": code_repos,
    }
