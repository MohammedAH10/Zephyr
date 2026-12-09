import asyncio
from typing import Literal, TypedDict

from langgraph.graph import END, StateGraph

from app.core.config import settings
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

NO_RESEARCH_MESSAGE = (
    "I couldn't find anything solid on that in my research sources right now. "
    "Try asking again with a little more detail."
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
    history: list[dict]


def _last_assistant_message(history: list[dict] | None) -> str:
    for turn in reversed(history or []):
        if turn.get("role") == "assistant":
            return str(turn.get("content", ""))
    return ""


def _contains_any(text: str, phrases: list[str]) -> bool:
    return any(phrase in text for phrase in phrases)


def _is_followup(text: str, history: list[dict] | None) -> bool:
    if not history:
        return False
    words = text.split()
    if len(words) > 6:
        return False
    followup_starts = (
        "and ",
        "but ",
        "so ",
        "then ",
        "what about",
        "how about",
        "why",
        "how",
        "more",
        "continue",
        "go on",
        "elaborate",
        "explain",
        "tell me more",
        "can you explain",
    )
    return text.startswith(followup_starts) or text in {"more", "continue", "go on", "why"}


def classify_intent(transcript: str, history: list[dict] | None = None) -> str:
    """Route a spoken turn.

    The previous version matched very broad words ("now", "tell me",
    "how do i"), which sent ordinary questions into the slow live-research
    path. This version only routes to research/build when the user clearly
    asks for it, and sends everything else to fast chat.
    """
    text = " ".join((transcript or "").lower().split())
    if not text:
        return "offer"

    schedule_keywords = [
        "schedule",
        "later",
        "not now",
        "remind me",
        "another time",
        "hold off",
        "hold the briefing",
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
        "source code",
        "clone the repo",
        "github",
        "git repo",
    ]

    build_phrases = [
        "how do i build",
        "how can i build",
        "how do i make",
        "how can i make",
        "how do i create",
        "how can i create",
        "want to build",
        "wanna build",
        "want to make",
        "want to create",
        "help me build",
        "help me make",
        "help me create",
        "can you build",
        "can you make",
        "can you create",
        "build me",
        "make me",
        "create me",
        "build a",
        "build an",
        "build the",
        "make a",
        "make an",
        "make the",
        "create a",
        "create an",
        "create the",
        "get started with",
        "getting started",
    ]

    intelligence_phrases = [
        "paper",
        "papers",
        "arxiv",
        "latest research",
        "recent research",
        "research on",
        "search for",
        "look up",
        "find papers",
        "what did you find",
        "anything important",
        "important update",
        "trend",
        "timeline",
        "concept",
        "implementation",
        "walk me through",
        "how did they build",
        "how did they implement",
    ]

    report_phrases = [
        "report now",
        "give me the briefing",
        "brief me",
        "what's the news",
        "what is the news",
        "latest news",
        "the news",
    ]

    confirmations = {
        "yes",
        "yeah",
        "yep",
        "sure",
        "ok",
        "okay",
        "go ahead",
        "do it",
        "tell me",
        "report",
        "now",
    }

    greetings = {
        "hello",
        "hi",
        "hey",
        "start",
        "zephyr",
        "hey zephyr",
        "ok zephyr",
    }

    # Small coding asks ("write a function that reverses a string") are
    # answered directly; sending them to paper search just adds latency.
    small_code_phrases = [
        "function",
        "script",
        "snippet",
        "regex",
        "one-liner",
        "sql query",
        "unit test",
    ]

    if _contains_any(text, schedule_keywords):
        return "schedule"
    if _contains_any(text, code_keywords):
        return "get_code"
    if _contains_any(text, small_code_phrases) and not _contains_any(
        text, ["paper", "papers", "research", "arxiv"]
    ):
        return "chat"
    if _contains_any(text, build_phrases):
        return "build"
    if _contains_any(text, intelligence_phrases):
        return "intelligence"
    if _contains_any(text, report_phrases) or "briefing" in text:
        return "report"

    if text in confirmations:
        last = _last_assistant_message(history).lower()
        if "would you like me to report" in last or "briefing" in last:
            return "report"
        return "chat"

    if text in greetings:
        return "offer"

    if _is_followup(text, history):
        return "chat"

    return "chat"


def _history_messages(state: AgentState) -> list[dict]:
    """Return the last N conversation messages, oldest first."""
    history = state.get("history") or []
    limit = max(0, settings.history_turns * 2)
    return [dict(turn) for turn in history[-limit:]] if limit else []


def _voice_system_prompt(extra: str = "") -> str:
    base = (
        "You are Zephyr, a sharp, friendly voice assistant. "
        "Keep spoken replies short: usually one or two sentences, and never more than four "
        "unless the user explicitly asks for detail. "
        "Never use markdown, bullet points, numbered lists, emojis, URLs, code blocks, "
        "or raw code; describe code in plain spoken words instead. "
        "Use the conversation history to understand follow-up questions. "
        "If you are not sure about something, say so briefly instead of inventing details."
    )
    return f"{base} {extra}".strip()


async def detect_intent(state: AgentState) -> AgentState:
    return {
        "intent": classify_intent(
            state.get("transcript", ""),
            state.get("history"),
        )
    }


async def offer_briefing(_: AgentState) -> AgentState:
    return {"response": OFFER_MESSAGE}


async def handle_schedule(_: AgentState) -> AgentState:
    return {"response": SCHEDULE_MESSAGE}


async def fetch_sources(_: AgentState) -> AgentState:
    try:
        sources = await asyncio.wait_for(
            fetch_latest_ai_news(),
            timeout=settings.news_timeout_seconds + 2,
        )
    except Exception:
        sources = []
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
            "content": _voice_system_prompt(
                "Summarize the latest AI/ML/tech developments for spoken delivery. "
                "Group related items together and keep the whole briefing under about 60 seconds."
            ),
        },
        *_history_messages(state),
        {
            "role": "user",
            "content": (
                "Give me a conversational spoken briefing based on these sources:\n\n"
                f"{source_text}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=500, temperature=0.4)
    return {"response": response}


async def retrieve_intelligence(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")

    results = research_store.search(transcript, limit=5)

    if not results and any(
        word in transcript.lower()
        for word in ["today", "latest", "recent", "important", "find", "search", "paper"]
    ):
        results = research_store.important(limit=5, min_score=0.0)

    if results:
        return {
            "intelligence_context": format_intelligence_context(results),
            "live": False,
        }

    if not settings.live_research_enabled:
        return {"intelligence_context": "", "live": False}

    # Live search is useful, but it must never hold the voice turn hostage.
    try:
        papers = await asyncio.wait_for(
            search_papers(transcript, limit=4, include_repos=False),
            timeout=settings.research_timeout_seconds,
        )
    except Exception:
        papers = []

    if not papers:
        return {"intelligence_context": "", "live": True}

    save_session(transcript, papers)
    return {"intelligence_context": format_papers_for_llm(papers), "live": True}


async def intelligence_response(state: AgentState) -> AgentState:
    context = state.get("intelligence_context", "")
    transcript = state.get("transcript", "")
    live = state.get("live", False)

    if not context:
        return {"response": NO_RESEARCH_MESSAGE}

    system_hint = (
        "These are live research results fetched just now from arXiv."
        if live
        else "Use the retrieved intelligence records as your source of truth."
    )
    message = [
        {
            "role": "system",
            "content": _voice_system_prompt(
                f"{system_hint} "
                "Answer the user's question directly first, then add one or two key details. "
                "Mention paper titles when useful. Do not invent implementation details."
            ),
        },
        *_history_messages(state),
        {
            "role": "user",
            "content": (
                f"User question:\n{transcript}\n\n"
                f"Retrieved intelligence context:\n{context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=400, temperature=0.4)
    return {"response": response}


async def live_paper_search(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    if not settings.live_research_enabled:
        return {"papers": [], "paper_context": ""}
    try:
        papers = await asyncio.wait_for(
            search_papers(transcript, limit=4, include_repos=False),
            timeout=settings.research_timeout_seconds,
        )
    except Exception:
        papers = []

    if not papers:
        return {"papers": [], "paper_context": ""}
    save_session(transcript, papers)
    return {"papers": papers, "paper_context": format_papers_for_llm(papers)}


async def _answer_directly(state: AgentState, hint: str) -> str:
    """Answer without research context, used when a lookup comes up empty."""
    message = [
        {
            "role": "system",
            "content": _voice_system_prompt(hint),
        },
        *_history_messages(state),
        {"role": "user", "content": state.get("transcript", "")},
    ]
    try:
        return await asyncio.wait_for(
            generate_response(message, max_tokens=settings.llm_max_tokens),
            timeout=settings.chat_timeout_seconds,
        )
    except asyncio.TimeoutError:
        return "I'm taking too long to answer that. Could you try again?"


async def build_response(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    context = state.get("paper_context", "")

    if not context:
        # Research came up empty (common for small coding requests). Answer
        # the question directly instead of failing with a research message.
        response = await _answer_directly(
            state,
            "The user wants help building or writing something. Give a short, "
            "practical spoken answer with the key steps, in plain words. "
            "Do not include code blocks, and do not mention searching for papers.",
        )
        return {"response": response}

    message = [
        {
            "role": "system",
            "content": _voice_system_prompt(
                "You help people build things by grounding their ideas in real research. "
                "Pick the single most relevant paper and explain only its core idea and the two or three "
                "main components. Do not list paper titles, do not mention more than one paper, "
                "do not include URLs, and do not use markdown. "
                "Finish by offering to walk through the implementation."
            ),
        },
        *_history_messages(state),
        {
            "role": "user",
            "content": (
                f"The user wants to build: {transcript}\n\n"
                f"Relevant research found:\n{context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=260, temperature=0.3)
    return {"response": response}


async def fetch_code(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    papers = state.get("papers", [])

    if not papers:
        session = get_recent_session()
        papers = session.get("papers", []) if session else []
    # Earlier research turns intentionally omit repositories for speed. Refresh
    # those papers with opt-in code lookup when the user asks for implementations.
    if papers and not any(paper.get("code_repos") for paper in papers):
        papers = []
    if not papers:
        try:
            papers = await asyncio.wait_for(
                search_papers(transcript or (get_recent_session() or {}).get("query", ""), limit=3, include_repos=True),
                timeout=settings.research_timeout_seconds + 4,
            )
        except Exception:
            papers = []
        if papers:
            save_session(transcript, papers)

    if not papers:
        return {
            "response": (
                "I couldn't find a paper or repo to pull code from. "
                "Ask me to research something first, like 'build a retrieval chatbot', then say 'get me the code'."
            )
        }

    best = max(
        papers,
        key=lambda p: max((r.get("stars") or 0) for r in p.get("code_repos", []))
        if p.get("code_repos")
        else -1,
    )
    repos = best.get("code_repos", [])

    if not repos:
        return {
            "response": (
                f"The paper '{best.get('title', '')[:80]}' doesn't seem to have a public "
                "implementation on GitHub that I could find. Want me to describe how to "
                "implement it instead?"
            )
        }

    try:
        readme = await asyncio.wait_for(
            fetch_github_readme(repos[0]["url"]),
            timeout=10.0,
        )
    except Exception:
        readme = None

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
            "content": _voice_system_prompt(
                "Walk the user through getting this repository running: what it implements, "
                "how to install it, and how to try a first run. Use the README as your source of truth. "
                "Mention the repo URL at the end."
            ),
        },
        *_history_messages(state),
        {
            "role": "user",
            "content": (
                f"User asked: {transcript}\n\n"
                f"Repository context:\n{code_context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=400, temperature=0.4)
    return {"response": response}


async def general_chat(state: AgentState) -> AgentState:
    message = [
        {
            "role": "system",
            "content": _voice_system_prompt(
                "If the user asks about recent AI research or papers, you may offer to look it up. "
                "Do not pretend you already searched unless the context contains results."
            ),
        },
        *_history_messages(state),
        {"role": "user", "content": state.get("transcript", "")},
    ]
    try:
        response = await asyncio.wait_for(
            generate_response(message, max_tokens=settings.llm_max_tokens),
            timeout=settings.chat_timeout_seconds,
        )
    except asyncio.TimeoutError:
        response = "I'm taking too long to answer that. Could you try again?"
    return {"response": response}


def route_by_intent(
    state: AgentState,
) -> Literal["offer", "report", "schedule", "chat", "intelligence", "build", "get_code"]:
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
