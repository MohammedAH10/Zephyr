from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Groq: speech-to-text + chat completions
    groq_api_key: str
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_stt_model: str = "whisper-large-v3-turbo"
    groq_llm_model: str = "openai/gpt-oss-20b"

    # ElevenLabs: text-to-speech
    elevenlabs_api_key: str
    elevenlabs_base_url: str = "https://api.elevenlabs.io/v1"
    elevenlabs_voice_id: str
    elevenlabs_model_id: str = "eleven_turbo_v2_5"
    elevenlabs_output_format: str = "mp3_44100_128"

    # Audio capture contract with web/lib/audio.js
    audio_sample_rate: int = 16000
    audio_frame_ms: int = 20

    # Turn endpointing
    vad_min_rms: float = 400.0
    vad_noise_ratio: float = 3.0
    vad_speech_start_ms: int = 200
    vad_silence_end_ms: int = 800
    vad_preroll_ms: int = 300
    vad_max_utterance_seconds: int = 20
    vad_min_utterance_ms: int = 400

    # Conversation
    llm_max_tokens: int = 400
    llm_temperature: float = 0.6
    history_turns: int = 8

    request_timeout_seconds: float = 45.0

    @property
    def tts_media_type(self) -> str:
        """Raw PCM output needs a WAV wrapper before the browser can decode it."""
        if self.elevenlabs_output_format.startswith("pcm_"):
            return "audio/wav"
        return "audio/mpeg"

    @property
    def tts_sample_rate(self) -> int | None:
        if not self.elevenlabs_output_format.startswith("pcm_"):
            return None
        return int(self.elevenlabs_output_format.split("_")[1])


settings = Settings()
