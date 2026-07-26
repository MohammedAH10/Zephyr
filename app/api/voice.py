from fastapi import APIRouter, UploadFile
from fastapi.responses import Response

from app.services.groq import transcribe
from app.services.elevenlabs import text_to_speech
from graph.agent import agent

router = APIRouter(prefix="/voice", tags=["voice"])

@router.get("/briefing-offer")
async def briefing_offer():
    result = await agent.ainvoke({"transcript": "", "intent": "", "sources": [], "response": ""})
    response_audio = await text_to_speech(result["response"])
    return Response(content=response_audio, media_type="audio/mpeg")

@router.post("/process")
async def process_audio(file: UploadFile):
    audio_bytes = await file.read()
    transcript = await transcribe(audio_bytes, file.filename or "audio.wav")
    result = await agent.ainvoke(
        {
            "transcript": transcript,
            "intent": "",
            "sources": [],
            "response": "",
        }
    )
    response_audio = await text_to_speech(result["response"])
    return Response(content=response_audio, media_type="audio/mpeg")