from typing import Literal, TypedDict

from langgraph.graph import END, StateGraph

from app.services.groq import generate_response
from app.services.news import fetch_latest_ai_news, format_sources_for_llm
from app.services.paper_research import (
    fetch_github_readme,
    format_papers_for_llm,
    get_recent_session,
    save_session,
    search_papers,
)
from app.services.research_loop import format_intelligence_context
from app.services.research_store import research_store

OFFER_MESSAGE = (
    "I've picked up some of the latest developments in AI, ML, and tech in general. "
    "Would you like me to report now, or should we schedule it for later?"
)

SCHEDULE_MESSAGE = (
    "Got it. I'll hold the briefing for now. "
    "Whenever you're ready, just say something like 'report now' or 'give me the briefing'."
)

class AgentState(TypedDict, total=False):
    transcript: str
    intent: str
    sources: list[dict]
    intelligence_context: str
    papers: list[dict]
    paper_context: str
    code_context: str
    live: bool
    response: str

def classify_intent(transcript: str) -> str:
    text = transcript.lower().strip()

    if not text:
        return "offer"

    schedule_keywords = [
        "schedule",
        "later",
        "not now",
        "remind me",
        "another time",
    ]

    code_keywords = [
        "get me the code",
        "give me the code",
        "show me the code",
        "get me the repo",
        "give me the repo",
        "find the repo",
        "where can i find the code",
        "where can i find the repo",
        "where's the code",
        "where is the code",
        "github",
        "git repo",
    ]

    build_keywords = [
        "how do i",
        "how can i",
        "want to build",
        "wanna build",
        "want to make",
        "build me",
        "help me build",
        "help me make",
        "help me create",
        "can you build",
        "can you make",
        "build a",
        "build an",
        "build the",
        "make a",
        "make an",
        "create a",
        "create an",
        "get started with",
        "getting started",
    ]

    intelligence_keywords = [
        "paper",
        "papers",
        "research",
        "intelligence",
        "what did you find",
        "anything important",
        "important update",
        "recent research",
        "latest research",
        "trend",
        "timeline",
        "concept",
        "implementation",
        "implement",
        "repo",
        "repository",
        "method",
        "architecture",
        "costudy",
        "co-study",
        "study this",
        "walk me through",
        "how did they build",
        "how did they implement",
    ]

    report_keywords = [
        "report now",
        "yes",
        "go ahead",
        "tell me",
        "brief me",
        "give me the briefing",
        "report",
        "now",
        "sure",
    ]

    offer_keywords = ["hello", "hi", "hey", "start", "zephyr"]

    if any(keyword in text for keyword in schedule_keywords):
        return "schedule"
    if any(keyword in text for keyword in code_keywords):
        return "get_code"
    if any(keyword in text for keyword in build_keywords):
        return "build"
    if any(keyword in text for keyword in intelligence_keywords):
        return "intelligence"
    if any(keyword in text for keyword in report_keywords):
        return "report"
    if any(keyword in text for keyword in offer_keywords):
        return "offer"
    return "chat"


async def detect_intent(state: AgentState) -> AgentState:
    return {"intent": classify_intent(state.get("transcript", ""))}

async def offer_briefing(_: AgentState) -> AgentState:
    return {"response": OFFER_MESSAGE}

async def handle_schedule(_: AgentState) -> AgentState:
    return {"response": SCHEDULE_MESSAGE}

async def fetch_sources(_: AgentState) -> AgentState:
    sources = await fetch_latest_ai_news()
    return {"sources": sources}

async def summarize_briefing(state: AgentState) -> AgentState:
    sources = state.get("sources", [])
    if not sources:
        return {
            "response": (
                "I tried to gather the latest AI and ML updates, but I couldn't reach my sources right now. "
                "Want me to try again in a moment?"
            )
        }

    source_text = format_sources_for_llm(sources)
    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a conversational voice assistant. "
                "Summarize the latest AI/ML/tech developments for spoken delivery. "
                "Sound natural, warm, and concise. "
                "Use short sentences. Avoid markdown, bullet symbols, and URLs. "
                "Group related items together. "
                "Keep the whole briefing under about 90 seconds when read aloud."
            ),
        },
        {
            "role": "user",
            "content": (
                "Give me a conversational spoken briefing based on these sources:\n\n"
                f"{source_text}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=500)
    return {"response": response}

async def retrieve_intelligence(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    results = research_store.search(transcript, limit=5)

    if not results and any(word in transcript.lower() for word in ["today", "latest", "recent", "important"]):
        results = research_store.important(limit=5, min_score=0.0)

    if results:
        return {
            "intelligence_context": format_intelligence_context(results),
            "live": False,
        }

    # no processed intelligence: go live to the internet
    papers = await search_papers(transcript, limit=4)
    if not papers:
        return {"intelligence_context": "", "live": True}
    save_session(transcript, papers)
    return {"intelligence_context": format_papers_for_llm(papers), "live": True}

async def intelligence_response(state: AgentState) -> AgentState:
    context = state.get("intelligence_context", "")
    transcript = state.get("transcript", "")
    live = state.get("live", False)

    if not context:
        return {
            "response": (
                "I tried to look this up live, but I couldn't reach my research sources right now. "
                "Want me to try again in a moment?"
            )
        }

    system_hint = (
        "These are live research results fetched just now from arXiv and GitHub."
        if live
        else "Use the retrieved intelligence records as your source of truth."
    )
    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a research intelligence voice assistant. "
                f"{system_hint} "
                "Help the user understand recent AI research, implementation relevance, concepts, and practical next steps. "
                "Mention paper titles and available repositories when useful. "
                "Do not invent implementation details that are not in the retrieved context. "
                "If the evidence is weak, say what is missing. "
                "Keep the answer concise and natural for spoken delivery."
            ),
        },
        {
            "role": "user",
            "content": (
                f"User question:\n{transcript}\n\n"
                f"Retrieved intelligence context:\n{context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=1400)
    return {"response": response}

async def live_paper_search(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    papers = await search_papers(transcript, limit=4)
    if not papers:
        return {"papers": [], "paper_context": ""}
    save_session(transcript, papers)
    return {"papers": papers, "paper_context": format_papers_for_llm(papers)}

async def build_response(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    context = state.get("paper_context", "")

    if not context:
        return {
            "response": (
                "I searched for research on that, but I couldn't find relevant papers right now. "
                "Try asking again with a bit more detail, like 'build a voice assistant that summarizes my inbox'."
            )
        }

    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a voice assistant that helps people build things by grounding "
                "their ideas in real research. "
                "Pick the single most relevant paper for what the user wants to build. "
                "Explain, in simple steps, how to implement that approach themselves. "
                "Break it down like you would for a capable developer who is new to the topic: "
                "core idea, main components, rough data/model setup, and an end-to-end flow. "
                "Keep sentences short and natural for spoken delivery. "
                "Avoid markdown, bullet symbols, and complex URLs. "
                "Mention the GitHub repo if one is listed. "
                "End by offering to pull up the actual code from GitHub and walk through it."
            ),
        },
        {
            "role": "user",
            "content": (
                f"The user wants to build: {transcript}\n\n"
                f"Relevant research found:\n{context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=1500)
    return {"response": response}

async def fetch_code(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    papers = state.get("papers", [])

    if not papers:
        session = get_recent_session()
        papers = session.get("papers", []) if session else []
    if not papers:
        papers = await search_papers(transcript, limit=3)
        if papers:
            save_session(transcript, papers)

    if not papers:
        return {
            "response": (
                "I couldn't find a paper or repo to pull code from. "
                "Ask me to research something first, like 'build a retrieval chatbot', then say 'get me the code'."
            )
        }

    best = max(papers, key=lambda p: max((r.get("stars") or 0) for r in p.get("code_repos", [])) if p.get("code_repos") else -1)
    repos = best.get("code_repos", [])

    if not repos:
        return {
            "response": (
                f"The paper '{best.get('title', '')[:80]}' doesn't seem to have a public "
                "implementation on GitHub that I could find. Want me to describe how to "
                "implement it instead?"
            )
        }

    readme = await fetch_github_readme(repos[0]["url"])
    code_context = (
        f"Paper: {best.get('title', '')}\n"
        f"arXiv: {best.get('paper_url', '')}\n"
        f"Repo: {repos[0].get('url', '')}"
    )
    if readme:
        code_context += f"\n\nRepo README (first part):\n{readme}"

    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a voice assistant helping the user work with a real GitHub repository. "
                "Walk them through getting this code running: what the repo implements, "
                "how to clone and install it, and how to try a first run. "
                "Use the README as your source of truth. "
                "Keep sentences short and natural for spoken delivery. "
                "Avoid markdown and bullet symbols. "
                "Mention the repo URL at the end."
            ),
        },
        {
            "role": "user",
            "content": (
                f"User asked: {transcript}\n\n"
                f"Repository context:\n{code_context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=1200)
    return {"response": response}

async def general_chat(state: AgentState) -> AgentState:
    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a helpful voice assistant. "
                "Respond concisely and naturally. "
                "If the user seems interested in AI news, you may offer a briefing. "
                "If the user asks about research intelligence, recent papers, concepts, trends, or implementation details, "
                "offer to search live: say you can look it up now, and they can ask like 'research retrieval augmented generation'."
            ),
        },
        {"role": "user", "content": state.get("transcript", "")},
    ]
    response = await generate_response(message)
    return {"response": response}

def route_by_intent(state: AgentState) -> Literal["offer", "report", "schedule", "chat", "intelligence", "build", "get_code"]:
    return state["intent"]  # type: ignore[return-value]

workflow = StateGraph(AgentState)

workflow.add_node("detect_intent", detect_intent)
workflow.add_node("offer_briefing", offer_briefing)
workflow.add_node("fetch_sources", fetch_sources)
workflow.add_node("summarize_briefing", summarize_briefing)
workflow.add_node("handle_schedule", handle_schedule)
workflow.add_node("retrieve_intelligence", retrieve_intelligence)
workflow.add_node("intelligence_response", intelligence_response)
workflow.add_node("live_paper_search", live_paper_search)
workflow.add_node("build_response", build_response)
workflow.add_node("fetch_code", fetch_code)
workflow.add_node("general_chat", general_chat)

workflow.set_entry_point("detect_intent")

workflow.add_conditional_edges(
    "detect_intent",
    route_by_intent,
    {
        "offer": "offer_briefing",
        "report": "fetch_sources",
        "schedule": "handle_schedule",
        "intelligence": "retrieve_intelligence",
        "build": "live_paper_search",
        "get_code": "fetch_code",
        "chat": "general_chat",
    },
)

workflow.add_edge("offer_briefing", END)
workflow.add_edge("fetch_sources", "summarize_briefing")
workflow.add_edge("summarize_briefing", END)
workflow.add_edge("handle_schedule", END)
workflow.add_edge("retrieve_intelligence", "intelligence_response")
workflow.add_edge("intelligence_response", END)
workflow.add_edge("live_paper_search", "build_response")
workflow.add_edge("build_response", END)
workflow.add_edge("fetch_code", END)
workflow.add_edge("general_chat", END)

agent = workflow.compile()
