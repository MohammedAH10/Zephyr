# Zephyr

Voice-activated AI research assistant.

- **STT:** Groq `whisper-large-v3-turbo`
- **LLM:** Groq `openai/gpt-oss-20b` (low reasoning effort for voice)
- **TTS:** ElevenLabs `eleven_flash_v2_5`, streamed as PCM
- **Backend:** FastAPI + LangGraph
- **Frontend:** Next.js in `web/`

## Run the backend

```bash
cp .env.example .env        # add your Groq + ElevenLabs keys
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

or:

```bash
./scripts/start_backend.sh
```

Health check: `GET /health`

## Latency notes

The pipeline is tuned for a fast spoken turn:

1. VAD stops the turn after 450 ms of silence and trims the tail to 150 ms.
2. Whisper runs with `language=en`, `temperature=0`, and a short prompt so
   short/noisy clips do not turn into hallucinated sentences.
3. Known Whisper hallucinations ("Thank you.", ".", "Thanks for watching")
   are dropped before they reach the agent.
4. Ordinary questions take the fast chat path. Live arXiv/news lookups only
   run when the user explicitly asks for research, code, or a briefing.
5. The LLM reply is shown immediately, then ElevenLabs streams raw PCM audio
   to the browser as it is generated (`response_audio_start/chunk/end`).
6. The microphone is muted while Zephyr speaks, so it never transcribes its
   own voice.

If a turn still feels slow, check:

- `ELEVENLABS_OUTPUT_FORMAT` — `mp3_44100_128` is much slower than
  `mp3_22050_32`. Streaming uses `ELEVENLABS_STREAM_FORMAT=pcm_16000`.
- `LLM_MAX_TOKENS` — keep it around 160 for chat.
- `AGENT_TIMEOUT_SECONDS`, `RESEARCH_TIMEOUT_SECONDS`,
  `NEWS_TIMEOUT_SECONDS` — hard ceilings for external sources.
- `NEWS_WEB_SEARCH_ENABLED=false` — DuckDuckGo adds several seconds and is
  not needed for the default briefing.

## Render free tier

Free Render web services spin down after inactivity. The first request after
a spin-down pays a cold start (often 30–60 s). Keep the service warm with an
uptime monitor (UptimeRobot, Better Stack, etc.) pinging `/health` every
10 minutes, or use:

```bash
./scripts/keep_warm.sh https://your-service.onrender.com/health
```

The server also pre-warms Whisper, the LLM, and ElevenLabs at startup.
