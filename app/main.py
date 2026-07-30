from fastapi import FastAPI

from app.api.intelligence import router as intelligence_router
from app.api.voice import router as voice_router

app = FastAPI(title="Zephyr")
app.include_router(voice_router)
app.include_router(intelligence_router)

@app.get("/health")
async def health():
    return {"status": "ok"}
