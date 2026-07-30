import json
import re
from typing import Any

from app.models.research import ResearchDocument
from app.services.groq import generate_response


PROJECT_RELEVANCE_TERMS = [
    "voice ai",
    "speech",
    "audio",
    "agent",
    "agents",
    "llm",
    "retrieval",
    "rag",
    "embedding",
    "implementation",
    "inference",
    "fastapi",
    "langgraph",
    "local model",
    "cuda",
    "whisper",
    "tts",
]


def _extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"```$", "", text).strip()

    try:
        return json.loads(text)
    except Exception:
        pass

    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("No JSON object found")
    return json.loads(match.group(0))


def _clamp_score(value: Any, default: float = 0.5) -> float:
    try:
        number = float(value)
    except Exception:
        number = default
    return max(0.0, min(1.0, number))


def heuristic_summary(document: ResearchDocument) -> str:
    content = document.content.strip()
    if len(content) <= 450:
        return content
    return content[:447].rstrip() + "..."


def heuristic_concepts(document: ResearchDocument) -> list[dict[str, str]]:
    text = f"{document.title} {document.content}".lower()
    concepts = []

    concept_map = {
        "LLM": ["llm", "large language model", "language model"],
        "Transformer": ["transformer", "attention"],
        "RAG": ["retrieval", "rag", "embedding"],
        "Voice AI": ["voice", "speech", "audio", "asr", "tts"],
        "Agent": ["agent", "tool use", "workflow"],
        "Inference": ["inference", "serving", "latency", "throughput"],
        "CUDA": ["cuda", "gpu", "nvidia", "triton"],
    }

    for name, keywords in concept_map.items():
        if any(keyword in text for keyword in keywords):
            concepts.append({"name": name, "type": "concept"})

    return concepts or [{"name": tag, "type": "tag"} for tag in document.tags[:5]]


def heuristic_importance(document: ResearchDocument) -> dict[str, float]:
    text = f"{document.title} {document.content}".lower()
    relevance_hits = sum(1 for term in PROJECT_RELEVANCE_TERMS if term in text)
    source_quality = {
        "arxiv": 0.82,
        "huggingface": 0.78,
        "towards_data_science": 0.65,
    }.get(document.source, 0.55)

    personal_relevance = min(1.0, 0.35 + relevance_hits * 0.1)
    novelty = 0.7 if any(word in text for word in ["new", "novel", "introduce", "propose"]) else 0.55
    impact = 0.75 if any(word in text for word in ["benchmark", "state-of-the-art", "efficient", "performance"]) else 0.55
    confidence = 0.72 if document.source == "arxiv" else 0.62
    overall = (
        novelty * 0.2
        + impact * 0.25
        + confidence * 0.15
        + personal_relevance * 0.3
        + source_quality * 0.1
    )

    return {
        "novelty": round(novelty, 3),
        "impact": round(impact, 3),
        "confidence": round(confidence, 3),
        "personal_relevance": round(personal_relevance, 3),
        "source_quality": round(source_quality, 3),
        "overall": round(overall, 3),
    }


async def analyze_document(document: ResearchDocument) -> dict[str, Any]:
    prompt = [
        {
            "role": "system",
            "content": (
                "You analyze AI research intelligence for a voice AI builder. "
                "Return only valid JSON. No markdown. "
                "The JSON shape must be: "
                "{"
                '"summary": string, '
                '"concepts": [{"name": string, "type": string}], '
                '"importance": {'
                '"novelty": number, "impact": number, "confidence": number, '
                '"personal_relevance": number, "source_quality": number, "overall": number'
                "}"
                "}. "
                "Scores must be between 0 and 1. "
                "Personal relevance should prioritize voice AI, agents, LLMs, retrieval, inference, local models, implementation, FastAPI, and LangGraph."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Source: {document.source}\n"
                f"Title: {document.title}\n"
                f"URL: {document.url}\n"
                f"Tags: {', '.join(document.tags)}\n\n"
                f"Content:\n{document.content[:6000]}"
            ),
        },
    ]

    try:
        raw = await generate_response(prompt, max_tokens=900)
        parsed = _extract_json_object(raw)
    except Exception:
        parsed = {}

    summary = str(parsed.get("summary") or heuristic_summary(document)).strip()
    concepts = parsed.get("concepts")
    if not isinstance(concepts, list):
        concepts = heuristic_concepts(document)

    normalized_concepts = []
    for concept in concepts[:15]:
        if isinstance(concept, dict):
            name = str(concept.get("name", "")).strip()
            concept_type = str(concept.get("type", "concept")).strip() or "concept"
        else:
            name = str(concept).strip()
            concept_type = "concept"
        if name:
            normalized_concepts.append({"name": name, "type": concept_type})

    importance = parsed.get("importance")
    if not isinstance(importance, dict):
        importance = heuristic_importance(document)

    normalized_importance = {
        "novelty": _clamp_score(importance.get("novelty")),
        "impact": _clamp_score(importance.get("impact")),
        "confidence": _clamp_score(importance.get("confidence")),
        "personal_relevance": _clamp_score(importance.get("personal_relevance")),
        "source_quality": _clamp_score(importance.get("source_quality")),
        "overall": _clamp_score(importance.get("overall")),
    }

    return {
        "summary": summary,
        "concepts": normalized_concepts,
        "importance": normalized_importance,
    }
