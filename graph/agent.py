from typing import Literal, TypedDict

from langgraph.graph import END, StateGraph

from app.services.groq import generate_response
from app.services.news import fetch_latest_ai_news, format_sources_for_llm
from app.services.research_retrieval import format_research_context, search_research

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
    research_results: list[dict]
    research_context: str
    response: str

def classify_intent(transcript: str) -> str:
    text = transcript.lower().strip()

    if not text:
        return "offer"

    research_keywords = [
        "paper",
        "papers",
        "research",
        "implementation",
        "implement",
        "code",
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
    
    schedule_keywords = [
        "schedule",
        "later",
        "not now",
        "remind me",
        "another time",
    ]
    
    offer_keywords = ["hello", "hi", "hey", "start", "zephyr"]

    if any(keyword in text for keyword in schedule_keywords):
        return "schedule"
    if any(keyword in text for keyword in research_keywords):
        return "research"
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

    response = await generate_response(message, max_tokens=1800)
    return {"response": response}

async def retrieve_research(state: AgentState) -> AgentState:
    transcript = state.get("transcript", "")
    results = search_research(transcript, limit=5)
    return {
        "research_results": results,
        "research_context": format_research_context(results),
    }

async def research_response(state: AgentState) -> AgentState:
    context = state.get("research_context", "")
    transcript = state.get("transcript", "")

    if not context:
        return {
            "response": (
                "I don't have indexed Papers with Code research material yet. "
                "Run the research ingestion first, then ask me again about the paper or implementation."
            )
        }

    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a research co-study voice assistant. "
                "Use the retrieved Papers with Code context as your source of truth. "
                "Help the user understand the paper, implementation, methods, and code repositories. "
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
                f"Retrieved research context:\n{context}"
            ),
        },
    ]

    response = await generate_response(message, max_tokens=1400)
    return {"response": response}

async def general_chat(state: AgentState) -> AgentState:
    message = [
        {
            "role": "system",
            "content": (
                "You are Zephyr, a helpful voice assistant. "
                "Respond concisely and naturally. "
                "If the user seems interested in AI news, you may offer a briefing."
            ),
        },
        {"role": "user", "content": state.get("transcript", "")},
    ]
    response = await generate_response(message)
    return {"response": response}

def route_by_intent(state: AgentState) -> Literal["offer", "report", "schedule", "chat"]:
    return state["intent"]  # type: ignore[return-value]

workflow = StateGraph(AgentState)

workflow.add_node("detect_intent", detect_intent)
workflow.add_node("offer_briefing", offer_briefing)
workflow.add_node("fetch_sources", fetch_sources)
workflow.add_node("summarize_briefing", summarize_briefing)
workflow.add_node("handle_schedule", handle_schedule)
workflow.add_node("retrieve_research", retrieve_research)
workflow.add_node("research_response", research_response)
workflow.add_node("general_chat", general_chat)

workflow.set_entry_point("detect_intent")

workflow.add_conditional_edges(
    "detect_intent",
    route_by_intent,
    {
        "offer": "offer_briefing",
        "report": "fetch_sources",
        "schedule": "handle_schedule",
        "research": "retrieve_research",
        "chat": "general_chat",
    },
)

workflow.add_edge("offer_briefing", END)
workflow.add_edge("fetch_sources", "summarize_briefing")
workflow.add_edge("summarize_briefing", END)
workflow.add_edge("handle_schedule", END)
workflow.add_edge("retrieve_research", "research_response")
workflow.add_edge("research_response", END)
workflow.add_edge("general_chat", END)

agent = workflow.compile()