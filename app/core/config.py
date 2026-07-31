from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    groq_api_key: str
    groq_stt_model: str = "whisper-large-v3"
    groq_llm_model: str = "llama-3.3-70b-versatile"

    elevenlabs_api_key: str
    elevenlabs_voice_id: str = "GB4oPxmwkZ8ej4qNF56p"
    elevenlabs_model_id: str = "eleven_v3"
    elevenlabs_output_format: str = "mp3_44100_128"

    intelligence_db_path: str = "./data/intelligence.sqlite3"

    realtime_sample_rate: int = 16000
    realtime_frame_ms: int = 20
    vad_min_rms: float = 450.0
    vad_noise_ratio: float = 3.0
    vad_speech_start_ms: int = 160
    vad_silence_end_ms: int = 700
    vad_preroll_ms: int = 300
    vad_max_utterance_seconds: int = 18

    wake_phrases: str = "zephyr,hey zephyr,ok zephyr"
    directed_session_ttl_seconds: int = 45
    allow_direct_without_wake: bool = False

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

    @property
    def wake_phrase_list(self) -> list[str]:
        return [phrase.strip() for phrase in self.wake_phrases.split(",") if phrase.strip()]

settings = Settings()
