from typing import Any

from urllib3.util import url

from datasets import load_dataset


def _value(obj: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = obj.get(key)
        if value not in (None, ""):
            return value
    return default


def _match_query(paper: dict[str, Any], query: str | None) -> bool:
    if not query:
        return True

    q = query.lower()
    title = _value(paper, "title", "paper_title").lower()
    abstract = _value(paper, "abstract").lower()

    return q in title or q in abstract

def _guess_category(text: str) -> list[str]:
    lowered = text.lower()

    category_keywords = {
        "Natural Language Processing": [
            "language",
            "llm",
            "transformer",
            "bert",
            "gpt",
            "token",
            "nlp",
            "translation",
        ],
        
        "Computer Vision": [
            "image",
            "vision",
            "object detection",
            "segmentation",
            "video",
            "diffusion",
            "cnn",
            "visual",
        ],

        "Reinforcement Learning":[
            "reinforcement",
            "policy",
            "reward",
            "agent",
            "rl",
            "markov",
            "Q-learning"
        ],

        "Speech": [
            "speech",
            "audio",
            "voice",
            "speaker",
            "asr",
            "tts"
        ],

        "Graph Machine Learning": [
            "graph",
            "node",
            "edge",
            "gnn",
        ],

        "Robotics": [
            "robot",
            "robotics",
            "control",
            "embodied",
        ],

        "Generative Models": [
            "generative",
            "diffusion",
            "vae",
            "gan",
            "text-to-image",
        ],
    }

    matches = []
    for category, keywords in category_keywords.items():
        if any(keyword in lowered for keyword in keywords):
            matches.append(category)

    return matches or ["Machine learning"]

def _load_code_links(limit: int=5000) -> dict[str, list[dict[str, Any]]]:
    links_by_arxiv_id: dict[str, list[dict[str, Any]]] = {}
    links_by_title: dict[str, list[dict[str, Any]]] = {}

    dataset = load_dataset(
        "pwc-archive/links-between-paper-and-code",
        split="train",
        streaming=True,
    )

    for index, item in enumerate(dataset):
        if index >=limit:
            break

        arxiv_id = str(_value(item, "paper_arxiv_id", "arxiv_id")).strip()
        title = str(_value(item, "paper_title", "title")).strip().lower()
        repo_url = _value(item, "repo_url", "repository_url", url)

        if not repo_url:
            continue

        repo = {
            "url": repo_url,
            "owner": "",
            "name": "",
            "framewor": "",
            "stars": 0,
            "is_official": bool(_value(item, "is_official", default=False)),
        }

        if arxiv_id:
            links_by_arxiv_id.setdefault(arxiv_id, []).append(repo)

        if title:
            links_by_title.setdefault(title, []).append(repo)

    links_by_arxiv_id['_by_title'] = links_by_title
    return links_by_arxiv_id


async def fetch_paperswithcode_papers(limit: int = 10, query: str | None = None,) -> list[dict[str, Any]]:
    papers = []
    code_links = _load_code_links()

    links_by_title = code_links.pop("_by_title", {})

    dataset = load_dataset(
        "pwc-archive/papers-with-abstracts",
        split="train",
        streaming=True,
    )

    for item in dataset:
        if not _match_query(item, query):
            continue

        title = str(_value(item, "title", "paper_title")).strip()
        abstract = str(_value(item, "abstract")).strip()
        arxiv_id = str(_value(item, "arxiv_id", "paper_arxiv_id")).strip()

        if not title:
            continue

        paper_url = _value(item, "paper_url", "url")
        if not paper_url and arxiv_id:
            paper_url = f"https://arxiv.org/abs/{arxiv_id}"

        text_for_category = f"{title}\n{abstract}"
        categories = _guess_category(text_for_category)

        repos = []
        if arxiv_id:
            repos.extend(code_links.get(arxiv_id, []))

        repos.extend(links_by_title.get(title.lower(), []))

        seen_repo_urls = set()
        deduped_repos = []
        for repo in repos:
            url = repo.get("url")
            if not url or url in seen_repo_urls:
                continue
            seen_repo_urls.add(url)
            deduped_repos.append(repo)

        papers.append(
            {
                "paper_id": arxiv_id or title.lower().replace(" ", "-")[:80],
                "title": title,
                "abstract": abstract,
                "paper_url": paper_url,
                "arxiv_id": arxiv_id,
                "published_date": str(_value(item, "published", "date", "published_date")),
                "categories": categories,
                "tasks": categories,
                "methods": [],
                "code_repos": deduped_repos,
            }
        )

        if len(papers) >= limit:
            break

    return papers