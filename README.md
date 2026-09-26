# Zephyr

Voice assistant. Speak a question, hear the answer spoken back.

## Stack

| Piece | Service |
| --- | --- |
| Speech to text | Groq `whisper-large-v3-turbo` |
| Chat | Groq `openai/gpt-oss-20b` |
| Speech synthesis | ElevenLabs |

## Setup

```bash
uv sync
cp .env.example .env    # then fill in the three API keys
./scripts/start_backend.sh
```

The backend logs a warning at startup if a credential does not look like a
valid key, so a bad key shows up immediately rather than mid-conversation.

## Running

```bash
./scripts/start_backend.sh          # background, logs to /tmp/zephyr-backend.log
uv run uvicorn app.main:app --reload # or in the foreground
```

Then open the Next.js UI in `web/`:

```bash
cd web && npm run dev
```

It talks to `http://127.0.0.1:8000` by default; the URL is editable from the
UI's settings panel.

## Checks

```bash
uv run python scripts/test_offline.py                        # 33 checks, no API calls
uv run python scripts/verify_voice.py clip.wav --save out.mp3 # one real turn, end to end
cd web && node tests/audio_queue.test.mjs                    # 8 checks on the audio queue
```

`verify_voice.py` streams a 16 kHz mono WAV over the real WebSocket exactly
as the browser does and prints every message that comes back, so it exercises
the same path the UI uses.

## How a turn works

1. The browser streams raw PCM16 audio and the server slices it into 20 ms
   frames, cutting a turn on 450 ms of silence against an adaptive noise
   floor. A short pre-roll is kept so the first syllable survives, and the
   dead air that ended the turn is trimmed off the tail.
2. The utterance is recognized in one pass and sent to the model, with the
   last few exchanges of this connection for context.
3. The reply is synthesized with ElevenLabs and streamed back as it is
   produced: one `response_audio_delta` per chunk carrying its index and
   sample rate, then `response_audio_end`. The browser queues those chunks
   and plays them back to back, so speech starts well before the reply is
   finished.

Nothing touches the disk at any point.

Mic audio is dropped while a turn is in flight so Zephyr cannot answer its
own voice through the speakers. Typed prompts skip recognition entirely.

`ELEVENLABS_OUTPUT_FORMAT` must be a `pcm_*` format for streaming to work,
since an mp3 chunk is not independently decodable. Setting an mp3 format
still works but sends the reply as one message, so playback waits for the
whole thing.

## Turning it down

If the mic cuts people off or interrupts too eagerly, these are the knobs:

| Setting | Effect |
| --- | --- |
| `VAD_SILENCE_END_MS` | longer waits before deciding you stopped talking |
| `VAD_MIN_RMS` | raise to ignore a noisy room, lower for a quiet mic |
| `VAD_SPEECH_START_MS` | longer run of sound required to start a turn |
| `VAD_MAX_UTTERANCE_SECONDS` | splits very long questions |
| `LLM_MAX_TOKENS` | shorter replies synthesize faster |

`PRETRANSCRIBE_ENABLED` re-runs recognition while you are still speaking so
only the tail is left to transcribe. It is off by default and not recommended:
it does not measurably speed anything up, garbles words at the split, and the
extra requests exceed the 20 requests/min limit Groq enforces on Whisper.
