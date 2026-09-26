import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.voice import router as voice_router
from app.config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    problems = check_credentials()
    if problems:
        logging.getLogger(__name__).warning("Credential problems: %s", "; ".join(problems))
    yield


def check_credentials() -> list[str]:
    problems = []
    if not settings.groq_api_key.startswith("gsk_"):
        problems.append("GROQ_API_KEY does not look like a Groq key (expected a 'gsk_' prefix)")
    if not settings.elevenlabs_api_key.startswith("sk_"):
        problems.append(
            "ELEVENLABS_API_KEY does not look like an ElevenLabs key "
            "(expected an 'sk_' prefix; a key ID will be rejected)"
        )
    if not settings.elevenlabs_voice_id:
        problems.append("ELEVENLABS_VOICE_ID is empty")
    return problems


app = FastAPI(title="Zephyr", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(voice_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
