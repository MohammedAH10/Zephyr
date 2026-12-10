import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.voice import router as voice_router
from app.core.config import settings
from app.services.warmup import warmup_services

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start warming the STT/LLM/TTS connections while the server boots.
    # The realtime handler waits for this task before the first turn.
    app.state.warmup_task = asyncio.create_task(warmup_services())
    yield
    task = getattr(app.state, "warmup_task", None)
    if task and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            logger.debug("Startup warmup task cancelled during shutdown")


app = FastAPI(title="Zephyr", version="0.3.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(voice_router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Report that the HTTP process is ready to accept requests."""
    return {"status": "ok"}
