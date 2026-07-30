import asyncio
import hashlib
import re
from html import unescape
from xml.etree import ElementTree

import feedparser
import httpx

from app.models.research import ResearchDocument


ARXIV_URL = (
    "https://export.arxiv.org/api/query"
    "?search_query=cat:cs.AI+OR+cat:cs.LG+OR+cat:cs.CL"
    "&sortBy=submittedDate&sortOrder=descending&max_results={limit}"
)

FEEDS = {
    "huggingface": "https://huggingface.co/blog/feed.xml",
    "towards_data_science": "https://towardsdatascience.com/feed",
}


def stable_id(*parts: str) -> str:
    raw = "|".join(part.strip() for part in parts if part).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def content_hash(document: ResearchDocument) -> str:
    raw = f"{document.source}|{document.url}|{document.title}|{document.content}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def clean_text(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def infer_tags(text: str) -> list[str]:
    lowered = text.lower()
    tag_keywords = {
        "llm": ["llm", "large language model", "language model", "gpt", "transformer"],
        "agents": ["agent", "tool use", "workflow", "langgraph"],
        "speech": ["speech", "voice", "audio", "asr", "tts", "whisper"],
        "retrieval": ["retrieval", "rag", "embedding", "vector"],
        "inference": ["inference", "serving", "latency", "throughput", "vllm"],
        "computer-vision": ["vision", "image", "segmentation", "object detection", "video"],
        "training": ["training", "fine-tuning", "pretraining", "alignment", "rlhf"],
        "hardware": ["cuda", "gpu", "h100", "nvidia", "triton", "metal"],
        "implementation": ["github", "code", "implementation", "library", "framework"],
    }

    tags = []
    for tag, keywords in tag_keywords.items():
        if any(keyword in lowered for keyword in keywords):
            tags.append(tag)
    return tags or ["ai"]


async def fetch_text(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url, timeout=25.0, follow_redirects=True)
    response.raise_for_status()
    return response.text


def parse_arxiv(xml_text: str) -> list[ResearchDocument]:
    root = ElementTree.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    docs = []

    for entry in root.findall("atom:entry", ns):
        title = clean_text(entry.findtext("atom:title", default="", namespaces=ns))
        summary = clean_text(entry.findtext("atom:summary", default="", namespaces=ns))
        author = ""
        author_node = entry.find("atom:author/atom:name", ns)
        if author_node is not None and author_node.text:
            author = clean_text(author_node.text)

        published_at = clean_text(entry.findtext("atom:published", default="", namespaces=ns))
        url = ""
        arxiv_id = clean_text(entry.findtext("atom:id", default="", namespaces=ns))

        for link_node in entry.findall("atom:link", ns):
            if link_node.attrib.get("rel") == "alternate":
                url = link_node.attrib.get("href", "")
                break
        url = url or arxiv_id

        if not title or not summary:
            continue

        content = f"{title}\n\n{summary}"
        docs.append(
            ResearchDocument(
                id=stable_id("arxiv", url, title),
                source="arxiv",
                url=url,
                title=title,
                author=author,
                published_at=published_at,
                content=content,
                tags=infer_tags(content),
                metadata={"arxiv_id": arxiv_id},
            )
        )

    return docs


def parse_feed(source: str, feed_text: str, limit: int) -> list[ResearchDocument]:
    parsed = feedparser.parse(feed_text)
    docs = []

    for entry in parsed.entries[:limit]:
        title = clean_text(entry.get("title", ""))
        summary = clean_text(entry.get("summary", "") or entry.get("description", ""))
        url = entry.get("link", "")
        author = clean_text(entry.get("author", ""))
        published_at = clean_text(entry.get("published", "") or entry.get("updated", ""))

        if not title or not summary:
            continue

        content = f"{title}\n\n{summary}"
        docs.append(
            ResearchDocument(
                id=stable_id(source, url, title),
                source=source,
                url=url,
                title=title,
                author=author,
                published_at=published_at,
                content=content,
                tags=infer_tags(content),
                metadata={},
            )
        )

    return docs


async def collect_research_documents(source_limit: int = 5) -> list[ResearchDocument]:
    docs: list[ResearchDocument] = []

    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(
            fetch_text(client, ARXIV_URL.format(limit=source_limit)),
            fetch_text(client, FEEDS["huggingface"]),
            fetch_text(client, FEEDS["towards_data_science"]),
            return_exceptions=True,
        )

    arxiv_xml, hf_feed, tds_feed = results

    if not isinstance(arxiv_xml, Exception):
        docs.extend(parse_arxiv(arxiv_xml))

    if not isinstance(hf_feed, Exception):
        docs.extend(parse_feed("huggingface", hf_feed, source_limit))

    if not isinstance(tds_feed, Exception):
        docs.extend(parse_feed("towards_data_science", tds_feed, source_limit))

    seen = set()
    unique_docs = []
    for doc in docs:
        key = doc.url or doc.id
        if key in seen:
            continue
        seen.add(key)
        unique_docs.append(doc)

    return unique_docs
