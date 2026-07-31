"""On-demand live research: arXiv paper search, GitHub code lookup, and
README fetching. Fetches from the internet when the user asks about
building or implementing something (no reliance on the pre-loaded
intelligence store)."""

import asyncio
import json
import re
import time
from typing import Any
from xml.etree import ElementTree

import httpx

ARXIV_SEARCH_URL = "https://export.arxiv.org/api/query"
ARXIV_QUERY = 'all:"{query}" AND (cat:cs.AI OR cat:cs.LG OR cat:cs.CL)'
GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"
GITHUB_RAW_README_URL = "https://api.github.com/repos/{owner}/{name}/readme"

_SESSION_TTL_SECONDS = 600
_REPO_CACHE_TTL_SECONDS = 300

_session: dict[str, Any] = {"query": None, "papers": [], "at": 0.0}
_repo_cache: dict[str, Any] = {"data": {}, "at": 0.0}


def _strip(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _parse_arxiv(xml_text: str) -> list[dict[str, str]]:
    root = ElementTree.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = []
    for entry in root.findall("atom:entry", ns):
        arxiv_id = ""
        url = ""
        for link in entry.findall("atom:link", ns):
            if link.attrib.get("rel") == "alternate":
                url = link.attrib.get("href", "")
                break
        match = re.search(r"abs/([^/]+)/?$", url)
        if match:
            arxiv_id = match.group(1)
        entries.append(
            {
                "arxiv_id": arxiv_id,
                "title": _strip(entry.findtext("atom:title", namespaces=ns) or ""),
                "abstract": _strip(entry.findtext("atom:summary", namespaces=ns) or ""),
                "paper_url": url or (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else ""),
                "published": _strip(entry.findtext("atom:published", namespaces=ns) or ""),
            }
        )
    return entries


async def _github_search(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """GitHub repo search by quoted paper title (best effort, rate-limited)."""
    now = time.monotonic()
    if now - _repo_cache["at"] > _REPO_CACHE_TTL_SECONDS:
        _repo_cache["data"] = {}
        _repo_cache["at"] = now

    cache_key = query.lower()[:120]
    cached = _repo_cache["data"].get(cache_key)
    if cached is not None:
        return cached

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        response = await client.get(
            GITHUB_SEARCH_URL,
            params={"q": query, "sort": "stars", "order": "desc", "per_page": limit},
        )
        if response.status_code != 200:
            _repo_cache["data"][cache_key] = []
            return []

        items = response.json().get("items", [])
        repos = [
            {
                "url": item.get("html_url", ""),
                "stars": item.get("stargazers_count") or 0,
                "description": (item.get("description") or "")[:200],
            }
            for item in items
            if item.get("html_url")
        ]
        _repo_cache["data"][cache_key] = repos
        return repos


async def _find_github_repos(title: str, limit: int = 3) -> list[dict[str, Any]]:
    """Find GitHub repos for a paper: quoted full title first, then a
    shortened title query. Falls back to scraping the GitHub HTML search
    page when the search API is rate-limited."""
    short = re.sub(r"[:]+$", "", title.strip()).strip()
    if not short:
        return []

    repos = await _github_search(f'"{short}"', limit=limit)
    if not repos and len(short.split()) >= 4:
        words = " ".join(short.split()[:8])
        repos = await _github_search(f'"{words}"', limit=limit)
    if not repos:
        repos = await _github_html_search(short, limit=limit)

    return repos


async def _github_html_search(title: str, limit: int = 3) -> list[dict[str, Any]]:
    """Rate-limit-free fallback: scrape the GitHub HTML search page."""
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        response = await client.get(
            "https://github.com/search",
            params={"q": f'"{title}"', "type": "repositories"},
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
        )
        if response.status_code != 200:
            return []

    match = re.search(
        r'<script type="application/json" data-target="react-app\.embeddedData">(.*?)</script>',
        response.text,
        re.S,
    )
    if not match:
        return []

    try:
        payload = json.loads(match.group(1)).get("payload", {})
        results = payload.get("results", [])
    except ValueError:
        return []

    repos = []
    for item in results[:limit]:
        name = item.get("hl_name")
        if not name:
            continue
        description = re.sub(r"<[^>]+>", "", item.get("hl_trunc_description") or "")
        repos.append(
            {
                "url": f"https://github.com/{name}",
                "stars": 0,
                "description": description[:200],
            }
        )
    return repos


STOPWORDS = {
    "a", "an", "the", "of", "for", "on", "in", "to", "with", "and", "or",
    "how", "do", "i", "can", "me", "you", "is", "it", "that", "this",
    "what", "build", "building", "make", "making", "want", "wanting",
}


def _arxiv_query(query: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in STOPWORDS][:6]
    if not words:
        return ""
    return " AND ".join(f"all:{word}" for word in words)


async def search_papers(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Live arXiv search for the query, with GitHub repos attached."""
    search_query = _arxiv_query(query)
    if not search_query:
        return []

    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        response = await client.get(
            ARXIV_SEARCH_URL,
            params={
                "search_query": search_query,
                "start": 0,
                "max_results": limit,
                "sortBy": "relevance",
            },
        )
        response.raise_for_status()
        xml_text = response.text

    papers = _parse_arxiv(xml_text)
    if not papers:
        return []

    # attach GitHub repos concurrently (best effort, per-paper deadline)
    async def attach(paper: dict[str, Any]) -> dict[str, Any]:
        try:
            paper["code_repos"] = await asyncio.wait_for(
                _find_github_repos(paper.get("title", "")), timeout=12.0
            )
        except Exception:
            paper["code_repos"] = []
        return paper

    try:
        papers = await asyncio.wait_for(
            asyncio.gather(*(attach(paper) for paper in papers)), timeout=45.0
        )
    except Exception:
        papers = [{"title": p.get("title", ""), "arxiv_id": p.get("arxiv_id", ""),
                   "abstract": p.get("abstract", ""), "paper_url": p.get("paper_url", ""),
                   "published": p.get("published", ""), "code_repos": []} for p in papers]

    return papers


def save_session(query: str, papers: list[dict[str, Any]]) -> None:
    _session.update({"query": query, "papers": papers, "at": time.monotonic()})


def get_recent_session() -> dict[str, Any] | None:
    if not _session["papers"]:
        return None
    if time.monotonic() - _session["at"] > _SESSION_TTL_SECONDS:
        return None
    return dict(_session)


async def fetch_github_readme(repo_url: str, max_chars: int = 6000) -> str | None:
    """Fetch a repo's README as raw markdown (best effort)."""
    match = re.match(r"https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)", repo_url or "")
    if not match:
        return None
    owner, name = match.group(1), match.group(2)

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        for branch in ("HEAD", "main", "master"):
            response = await client.get(
                f"https://raw.githubusercontent.com/{owner}/{name}/{branch}/README.md"
            )
            if response.status_code == 200 and response.text.strip():
                return response.text[:max_chars]

        response = await client.get(
            GITHUB_RAW_README_URL.format(owner=owner, name=name),
            headers={"Accept": "application/vnd.github.raw"},
        )
        if response.status_code == 200:
            return response.text[:max_chars]

    return None


def format_papers_for_llm(papers: list[dict[str, Any]]) -> str:
    blocks = []
    for index, paper in enumerate(papers, start=1):
        repo_text = ""
        if paper.get("code_repos"):
            repo_text = "\nCode: " + "; ".join(repo["url"] for repo in paper["code_repos"][:3])
        blocks.append(
            f"[{index}] {paper.get('title', '(untitled)')}\n"
            f"arXiv: {paper.get('paper_url', '')}\n"
            f"Published: {paper.get('published', '')}\n"
            f"Abstract: {paper.get('abstract', '')[:900]}{repo_text}"
        )
    return "\n\n".join(blocks)


if __name__ == "__main__":
    async def _main() -> None:
        papers = await search_papers("retrieval augmented generation chatbot", limit=3)
        print(f"Found {len(papers)} papers")
        for paper in papers:
            print("-", paper["title"][:80], "| repos:", [r["url"] for r in paper["code_repos"]][:2])

    asyncio.run(_main())
