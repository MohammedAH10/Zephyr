from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Groq: speech-to-text + chat --------------------------------
    groq_api_key: str
    groq_stt_model: str = "whisper-large-v3-turbo"
    groq_stt_language: str = "en"
    groq_stt_prompt: str = (
        "Zephyr is a voice assistant for AI research. "
        "Terms: Zephyr, arXiv, LLM, RAG, Groq, ElevenLabs, FastAPI, LangGraph."
    )
    groq_stt_timeout_seconds: float = 20.0

    groq_llm_model: str = "openai/gpt-oss-20b"
    groq_reasoning_effort: str = "low"
    groq_llm_timeout_seconds: float = 30.0
    llm_temperature: float = 0.5
    llm_max_tokens: int = 400
    history_turns: int = 8

    # --- ElevenLabs: text-to-speech ---------------------------------
    elevenlabs_api_key: str
    elevenlabs_voice_id: str = "GB4oPxmwkZ8ej4qNF56p"
    elevenlabs_model_id: str = "eleven_flash_v2_5"
    # Used when streaming is disabled or unavailable.
    elevenlabs_output_format: str = "mp3_22050_32"
    # Raw PCM is ideal for streaming: no container/decode delay.
    elevenlabs_stream_format: str = "pcm_16000"
    elevenlabs_optimize_streaming_latency: int = 2
    tts_streaming: bool = True
    tts_max_chars: int = 600

    # --- Research store ---------------------------------------------
    intelligence_db_path: str = "./data/intelligence.sqlite3"

    # --- Realtime audio / VAD ---------------------------------------
    realtime_sample_rate: int = Field(
        default=16000,
        validation_alias=AliasChoices("REALTIME_SAMPLE_RATE", "AUDIO_SAMPLE_RATE"),
    )
    realtime_frame_ms: int = Field(
        default=20,
        validation_alias=AliasChoices("REALTIME_FRAME_MS", "AUDIO_FRAME_MS"),
    )
    vad_min_rms: float = 450.0
    vad_noise_ratio: float = 3.0
    vad_speech_start_ms: int = 160
    vad_silence_end_ms: int = 450
    vad_preroll_ms: int = 300
    vad_max_utterance_seconds: int = 18
    # Ignore coughs, taps, and short noise bursts that Whisper turns into
    # "Thank you." / "." hallucinations.
    vad_min_utterance_ms: int = 300
    vad_trailing_silence_ms: int = 150

    wake_phrases: str = "zephyr,hey zephyr,ok zephyr"
    directed_session_ttl_seconds: int = 45
    allow_direct_without_wake: bool = True

    # --- Agent / external services ----------------------------------
    agent_timeout_seconds: float = 20.0
    chat_timeout_seconds: float = 12.0
    research_timeout_seconds: float = 12.0
    news_timeout_seconds: float = 8.0
    news_cache_ttl_seconds: int = 300
    news_web_search_enabled: bool = False
    live_research_enabled: bool = True

    pwc_api_base_url: str = "https://paperswithcode.com/api/v1"

    cors_origins: str = "*"

    vector_db_path: str = "./data/vector_db"
    vector_table_name: str = "research_chunks"

    embedding_model_repo: str = "Xenova/all-MiniLM-L6-v2"
    embedding_onnx_file: str = "onnx/model_quantized.onnx"
    embedding_tokenizer_file: str = "tokenizer.json"
    embedding_max_length: int = 256
    embedding_dimension: int = 384

    @property
    def wake_phrase_list(self) -> list[str]:
        return [phrase.strip() for phrase in self.wake_phrases.split(",") if phrase.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def tts_stream_sample_rate(self) -> int:
        """Extract the sample rate from a format such as pcm_16000."""
        try:
            return int(self.elevenlabs_stream_format.rsplit("_", 1)[-1])
        except (ValueError, IndexError):
            return 16000

    @property
    def tts_stream_media_type(self) -> str:
        if self.elevenlabs_stream_format.startswith("pcm_"):
            return "audio/pcm"
        return "audio/mpeg"


settings = Settings()
