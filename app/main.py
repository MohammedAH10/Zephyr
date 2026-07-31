from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.intelligence import router as intelligence_router
from app.api.voice import router as voice_router

app = FastAPI(title="Zephyr")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(voice_router)
app.include_router(intelligence_router)

@app.get("/health")
async def health():
    return {"status": "ok"}
