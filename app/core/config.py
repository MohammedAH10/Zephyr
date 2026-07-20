from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    groq_api_key: str
    groq_stt_model: str = "whisper-large-v3"
    groq_llm_model: str = "llama-3.3-70b-versatile"
    elevenlabs_api_key: str
    elevenlabs_voice_id: str = "MzqUf1HbJ8UmQ0wUsx2p"
    elevenlabs_model_id: str = "eleven_v3"

    class Config:
        env_file = ".env"

settings = Settings()
