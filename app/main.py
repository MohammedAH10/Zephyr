from fastapi import FastAPI

from app.api.research import router as research_router
from app.api.voice import router as voice_router

app = FastAPI(title="Zephyr")
app.include_router(voice_router)
app.include_router(research_router)

@app.get("/health")
async def health():
    return {"status": "ok"}
