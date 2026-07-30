from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    groq_api_key: str
    groq_stt_model: str = "whisper-large-v3"
    groq_llm_model: str = "llama-3.3-70b-versatile"

    elevenlabs_api_key: str
    elevenlabs_voice_id: str = "GB4oPxmwkZ8ej4qNF56p"
    elevenlabs_model_id: str = "eleven_v3"

    intelligence_db_path: str = "./data/intelligence.sqlite3"

    pwc_api_base_url: str = "https://paperswithcode.com/api/v1"

    vector_db_path: str = "./data/vector_db"
    vector_table_name: str = "research_chunks"

    embedding_model_repo: str = "Xenova/all-MiniLM-L6-v2"
    embedding_onnx_file: str = "onnx/model_quanntized.onnx"
    embedding_tokenizer_file: str = "tokenizer.json"
    embedding_max_length: int = 256
    embedding_dimension: int = 384

    class Config:
        env_file = ".env"

settings = Settings()
