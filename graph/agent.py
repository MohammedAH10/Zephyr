from typing import Literal

from langgraph.graph import END, StateGraph
from typing_extensions import TypeDict

from app.services.groq import generate_response

class AgentState(TypeDict):
    transcript: str
    response: str

async def call_llm(state: AgentState) -> AgentState:
    messages = [
        {
            "role": "system",
            "content": "You are a helpful voice assistant. Respond concisely and naturally.",
        },
        {"role": "user", "content": state["transcript"]},
    ]

    response = await generate_response(messages)
    return {"response": response}

def should_continue(state: AgentState) -> Literal["end"]:
    return "end"


workflow = StateGraph(AgentState)
workflow.add_node("llm", call_llm)
workflow.set_entry_point("llm")
workflow.add_conditional_edges("llm", should_continue, {"end": END})

agent = workflow.compile()