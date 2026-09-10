import asyncio
from xml.etree import ElementTree

import feedparser
import httpx
from duckduckgo_search import DDGS 

# Arxiv API client
ARXIV_URL = (
    "http://export.arxiv.org/api/query"
    "?search_query=cat:cs.AI+OR+cat:cs.LG+OR+cat:cs.CL"
    "&sortBy=submittedDate&sortOrder=descending&max_results=5"
)

# Feeds from HF and TowardsDataScience
# TO DO: Add more feeds later
FEEDS = {
    "huggingface": "https://huggingface.co/blog/feed.xml",
    "towards_data_science": "https://towardsdatascience.com/feed",
}

async def _fetch_text(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url, timeout=20.0, follow_redirects=True)
    response.raise_for_status()
    return response.text 

def _parse_arxiv(xml_text: str) -> list[dict]:
    root = ElementTree.fromstring(xml_text)
    ns = {'atom': 'http://www.w3.org/2005/Atom'}
    items = []

    for entry in root.findall('atom:entry', ns):
        title = (entry.findtext('atom:title', namespaces=ns or "").strip())
        summary = (entry.findtext('atom:summary', namespaces=ns or "").strip())
        link = ""

        for link_node in entry.findall('atom:link', ns):
            if link_node.attrib.get("rel") == "alternate":
                link = link_node.attrib.get("href")
                break

        items.append(
            {
                "source": "arxiv",
                "title": title,
                "summary": summary[:500],
                "url": link,
            }
        )

    return items

def _parse_feed(source: str, feed_text: str) -> list[dict]:
    parsed = feedparser.parse(feed_text)
    items = []

    for entry in parsed.entries[:5]:
        items.append(
            {
                "source": source,
                "title": entry.get("title", "").strip(),
                "summary": (entry.get("summary", "") or entry.get("description", "")).strip()[:500],
                "url": entry.get("link", ""),
            }
        )

    return items

def _search_web(query: str, max_results: int = 5) -> list[dict]:
    results = []
    with DDGS() as ddgs:
        for item in ddgs.text(query, max_results=max_results):
            results.append(
                {
                    "source": "web",
                    "title": item.get("title", "").strip(),
                    "summary": item.get("body", "").strip()[:500],
                    "url": item.get("link", ""),
                }
            )
    return results

async def fetch_latest_ai_news() -> list[dict]:
    items: list[dict] = []

    # Fetch Arxiv news
    async with httpx.AsyncClient() as client:
        arxiv_xml, hf_feed, tds_feed = await asyncio.gather(
            _fetch_text(client, ARXIV_URL),
            _fetch_text(client, FEEDS["huggingface"]),
            _fetch_text(client, FEEDS["towards_data_science"]),
            return_exceptions=True,
        )

        if not isinstance(arxiv_xml, Exception):
            items.extend(_parse_arxiv(arxiv_xml))

        if not isinstance(hf_feed, Exception):
            items.extend(_parse_feed("huggingface", hf_feed))

        if not isinstance(tds_feed, Exception):
            items.extend(_parse_feed("towards_data_science", tds_feed))
    
    try:
        web_results = await asyncio.wait_for(
            asyncio.to_thread(
                _search_web,
                "Latest AI machine learning LLM research breakthroughs site:arxiv.org OR site:huggingface.co",
                5,
            ),
            timeout=6.0,
        )
        items.extend(web_results)
    except Exception:
        pass

    return items[:20]

def format_sources_for_llm(sources: list[dict]) -> str:
    blocks = []
    for idx, item in enumerate(sources, start=1):
        blocks.append(
            f"{idx}. [{item['source']}] {item['title']}\n"
            f"URL: {item['url']}\n"
            f"Summary: {item['summary']}"
        )

    return "\n\n".join(blocks)

if __name__ == "__main__":
    async def _main():
        news = await fetch_latest_ai_news()
        print(f"Fetched {len(news)} items\n")
        for item in news[:5]:
            print(f"- [{item['source']}] {item['title']}")

    asyncio.run(_main())
