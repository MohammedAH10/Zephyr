from fastapi import FastAPI

from app.api.voice import router

app = FastAPI(title="Zephyr")
app.include_router(router)

@app.get("/health")
async def health():
    return {"status": "ok"}
