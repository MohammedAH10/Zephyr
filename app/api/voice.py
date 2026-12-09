import asyncio
import base64
import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response

from app.core.config import settings
from app.services.elevenlabs import clean_for_speech, stream_text_to_speech, text_to_speech
from app.services.groq import transcribe
from app.services.realtime_voice import (
    DirectedSpeechDecision,
    DirectedSpeechGate,
    RealtimeVad,
    VadTurn,
    pcm16_to_wav_bytes,
)
from graph.agent import agent

router = APIRouter(prefix="/voice", tags=["voice"])
logger = logging.getLogger(__name__)
MAX_AUDIO_UPLOAD_BYTES = 25 * 1024 * 1024


async def _run_agent(transcript: str, history: list[dict]) -> str:
    state = {
        "transcript": transcript,
        "intent": "",
        "sources": [],
        "response": "",
        "history": list(history),
    }
    try:
        result = await asyncio.wait_for(
            agent.ainvoke(state),
            timeout=settings.agent_timeout_seconds,
        )
        response = (result.get("response") or "").strip()
    except asyncio.TimeoutError:
        logger.warning("Agent timed out after %.1fs", settings.agent_timeout_seconds)
        response = (
            "I'm taking too long to look that up. "
            "Try asking me something a little simpler."
        )
    except Exception:
        logger.exception("Agent response failed")
        response = "I ran into a problem answering that. Please try again."

    return response or "I'm sorry, I didn't catch that."


@router.get("/briefing-offer")
async def briefing_offer():
    result = await agent.ainvoke(
        {
            "transcript": "",
            "intent": "",
            "sources": [],
            "response": "",
            "history": [],
        }
    )
    response_audio, media_type = await text_to_speech(result["response"])
    return Response(content=response_audio, media_type=media_type)


@router.post("/process")
async def process_audio(file: UploadFile):
    audio_bytes = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
    if len(audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Audio upload exceeds the 25 MB limit.")
    transcript = await transcribe(audio_bytes, file.filename or "audio.wav")
    response_text = clean_for_speech(
        await _run_agent(transcript, []),
        settings.tts_max_chars,
    ).strip()
    response_audio, media_type = await text_to_speech(response_text)
    return Response(content=response_audio, media_type=media_type)


@router.websocket("/realtime")
async def realtime_voice(websocket: WebSocket):
    await websocket.accept()

    vad = RealtimeVad()
    directed_gate = DirectedSpeechGate()
    history: list[dict] = []
    turn_queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=3)
    send_lock = asyncio.Lock()
    runtime = {"speaking": False}

    async def safe_send(payload: dict) -> None:
        async with send_lock:
            try:
                await websocket.send_json(payload)
            except (WebSocketDisconnect, RuntimeError):
                pass
            except Exception:
                logger.debug("WebSocket send failed", exc_info=True)

    def remember(role: str, content: str) -> None:
        if not content:
            return
        history.append({"role": role, "content": content})
        keep = max(2, settings.history_turns * 2)
        del history[:-keep]

    async def send_audio(text: str) -> None:
        spoken = clean_for_speech(text, settings.tts_max_chars)
        if not spoken:
            return

        runtime["speaking"] = True
        try:
            if settings.tts_streaming:
                chunks_sent = 0
                try:
                    await safe_send(
                        {
                            "type": "response_audio_start",
                            "media_type": settings.tts_stream_media_type,
                            "sample_rate": settings.tts_stream_sample_rate,
                        }
                    )
                    pending = bytearray()
                    first_chunk = True
                    async for chunk in stream_text_to_speech(spoken):
                        if not chunk:
                            continue
                        pending.extend(chunk)
                        # Send the first chunk immediately, then batch the
                        # rest into ~4 KB frames to cut WebSocket overhead.
                        if first_chunk or len(pending) >= 4096:
                            chunks_sent += 1
                            await safe_send(
                                {
                                    "type": "response_audio_chunk",
                                    "audio_base64": base64.b64encode(bytes(pending)).decode("ascii"),
                                }
                            )
                            pending.clear()
                            first_chunk = False
                    if pending:
                        chunks_sent += 1
                        await safe_send(
                            {
                                "type": "response_audio_chunk",
                                "audio_base64": base64.b64encode(bytes(pending)).decode("ascii"),
                            }
                        )
                    if chunks_sent:
                        await safe_send({"type": "response_audio_end"})
                        return
                except Exception:
                    logger.exception("Streaming text-to-speech failed")
                    if chunks_sent:
                        # Let already queued audio finish cleanly.
                        await safe_send({"type": "response_audio_end"})
                        return

            audio, media_type = await text_to_speech(spoken)
            if not audio:
                await safe_send({"type": "error", "message": "No audio was generated."})
                return
            await safe_send(
                {
                    "type": "response_audio",
                    "media_type": media_type,
                    "audio_base64": base64.b64encode(audio).decode("ascii"),
                }
            )
        except Exception:
            logger.exception("Text-to-speech failed")
            await safe_send({"type": "error", "message": "Text-to-speech failed."})
        finally:
            runtime["speaking"] = False
            vad.reset()

    async def handle_transcript(transcript: str, directed: bool = False) -> None:
        decision = (
            directed_gate.evaluate(transcript)
            if not directed
            else DirectedSpeechDecision(
                accepted=True,
                reason="text_prompt",
                transcript=transcript,
                cleaned_transcript=" ".join((transcript or "").split()),
            )
        )

        await safe_send(
            {
                "type": "transcript",
                "text": transcript,
                "accepted": decision.accepted,
                "reason": decision.reason,
                "active": directed_gate.is_active,
            }
        )

        if not decision.accepted:
            await safe_send(
                {
                    "type": "ignored",
                    "reason": decision.reason,
                    "transcript": transcript,
                }
            )
            return

        user_text = decision.cleaned_transcript.strip()
        if not user_text:
            await safe_send({"type": "ignored", "reason": "empty_transcript"})
            return

        await safe_send({"type": "status", "state": "thinking"})
        response_text = clean_for_speech(
            await _run_agent(user_text, history),
            settings.tts_max_chars,
        ).strip()
        if not response_text:
            response_text = "I'm sorry, I didn't catch that."
        remember("user", user_text)
        remember("assistant", response_text)

        # Show the text immediately; audio follows as soon as it is ready.
        await safe_send({"type": "response_text", "text": response_text})
        await send_audio(response_text)

    async def process_turn(turn: VadTurn) -> None:
        if turn.duration_ms < 250 or turn.speech_ms < settings.vad_min_utterance_ms:
            await safe_send(
                {
                    "type": "ignored",
                    "reason": "too_short",
                    "duration_ms": turn.duration_ms,
                    "speech_ms": turn.speech_ms,
                }
            )
            return

        await safe_send(
            {
                "type": "speech_ended",
                "duration_ms": turn.duration_ms,
                "speech_ms": turn.speech_ms,
                "reason": turn.reason,
            }
        )

        wav_bytes = pcm16_to_wav_bytes(turn.audio_pcm, vad.sample_rate)
        transcript = (await transcribe(wav_bytes, "realtime.wav")).strip()
        if not transcript:
            await safe_send({"type": "ignored", "reason": "no_speech"})
            return

        await handle_transcript(transcript, directed=False)

    async def turn_worker() -> None:
        while True:
            kind, payload = await turn_queue.get()
            try:
                if kind == "audio":
                    await process_turn(payload)
                elif kind == "prompt":
                    await handle_transcript(payload, directed=True)
            except asyncio.CancelledError:
                raise
            except (WebSocketDisconnect, RuntimeError):
                pass
            except Exception:
                logger.exception("Turn processing failed")
                await safe_send({"type": "error", "message": "Something went wrong processing that turn."})
            finally:
                turn_queue.task_done()

    async def enqueue(kind: str, payload: Any) -> None:
        try:
            turn_queue.put_nowait((kind, payload))
        except asyncio.QueueFull:
            await safe_send({"type": "ignored", "reason": "busy"})

    # Give the startup warmup a chance to finish so the first spoken turn
    # does not pay the Whisper/ElevenLabs cold-start penalty.
    warmup_task = getattr(websocket.app.state, "warmup_task", None)
    if warmup_task is not None and not warmup_task.done():
        try:
            await asyncio.wait_for(asyncio.shield(warmup_task), timeout=15)
        except (asyncio.TimeoutError, Exception):
            pass

    worker = asyncio.create_task(turn_worker())

    await websocket.send_json(
        {
            "type": "ready",
            "sample_rate": vad.sample_rate,
            "frame_ms": vad.frame_ms,
            "tts_streaming": settings.tts_streaming,
            "tts_sample_rate": settings.tts_stream_sample_rate,
            "message": "Stream PCM16 mono audio. Say 'Zephyr' to activate the assistant.",
        }
    )

    try:
        while True:
            message = await websocket.receive()

            if message["type"] == "websocket.disconnect":
                break

            audio_bytes = message.get("bytes")
            text_message = message.get("text")

            if audio_bytes is not None:
                # Never let the assistant transcribe its own TTS playback.
                if runtime["speaking"]:
                    continue
                for turn in vad.accept_audio(audio_bytes):
                    await enqueue("audio", turn)
                continue

            if text_message is None:
                continue

            try:
                payload = json.loads(text_message)
            except json.JSONDecodeError:
                await safe_send({"type": "error", "message": "Invalid JSON text message"})
                continue

            message_type = payload.get("type")
            if message_type == "flush":
                turn = vad.flush()
                if turn is not None:
                    await enqueue("audio", turn)
            elif message_type == "ping":
                await safe_send({"type": "pong"})
            elif message_type == "prompt":
                text = (payload.get("text") or "").strip()
                if not text:
                    await safe_send({"type": "error", "message": "Prompt text is empty"})
                    continue
                await enqueue("prompt", text)
            elif message_type == "playback_done":
                runtime["speaking"] = False
                vad.reset()
            else:
                await safe_send(
                    {
                        "type": "error",
                        "message": f"Unsupported message type: {message_type}",
                    }
                )
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.exception("Realtime websocket failed")
        await safe_send({"type": "error", "message": str(exc)})
    finally:
        worker.cancel()
        try:
            await worker
        except (asyncio.CancelledError, Exception):
            pass


@router.get("/realtime/client", response_class=HTMLResponse)
async def realtime_voice_client():
    return """
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Zephyr Realtime Voice</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 900px; margin: 40px auto; line-height: 1.45; }
    button { padding: 10px 14px; margin-right: 8px; }
    pre { background: #111; color: #eee; padding: 16px; border-radius: 8px; white-space: pre-wrap; min-height: 260px; }
  </style>
</head>
<body>
  <h1>Zephyr Realtime Voice</h1>
  <p>Click start, allow microphone access, then say: <strong>“Zephyr, what is retrieval augmented generation?”</strong></p>
  <button id="start">Start</button>
  <button id="stop" disabled>Stop</button>
  <pre id="log"></pre>

  <script>
    const logEl = document.getElementById("log");
    const startBtn = document.getElementById("start");
    const stopBtn = document.getElementById("stop");

    let socket;
    let audioContext;
    let processor;
    let source;
    let stream;
    let silentGain;
    let pcmChunks = [];
    let pcmSampleRate = 16000;

    function log(message, data) {
      const line = data ? `${message} ${JSON.stringify(data, null, 2)}` : message;
      logEl.textContent += line + "\\n";
      logEl.scrollTop = logEl.scrollHeight;
    }

    function downsampleTo16k(float32Samples, inputRate) {
      const outputRate = 16000;
      if (inputRate === outputRate) return float32Samples;

      const ratio = inputRate / outputRate;
      const outputLength = Math.floor(float32Samples.length / ratio);
      const output = new Float32Array(outputLength);

      for (let i = 0; i < outputLength; i++) {
        const index = Math.floor(i * ratio);
        output[i] = float32Samples[index];
      }
      return output;
    }

    function floatToPcm16(float32Samples) {
      const buffer = new ArrayBuffer(float32Samples.length * 2);
      const view = new DataView(buffer);
      for (let i = 0; i < float32Samples.length; i++) {
        let sample = Math.max(-1, Math.min(1, float32Samples[i]));
        view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      }
      return buffer;
    }

    function playMp3Base64(audioBase64) {
      const audio = new Audio("data:audio/mpeg;base64," + audioBase64);
      audio.play();
    }

    function playPcmChunks() {
      if (!pcmChunks.length || !audioContext) return;
      const total = pcmChunks.reduce((n, c) => n + c.length, 0);
      const bytes = new Uint8Array(total);
      let offset = 0;
      for (const chunk of pcmChunks) { bytes.set(chunk, offset); offset += chunk.length; }
      const int16 = new Int16Array(bytes.buffer);
      const buffer = audioContext.createBuffer(1, int16.length, pcmSampleRate);
      const data = buffer.getChannelData(0);
      for (let i = 0; i < int16.length; i++) data[i] = int16[i] / 32768;
      const src = audioContext.createBufferSource();
      src.buffer = buffer;
      src.connect(audioContext.destination);
      src.start();
      pcmChunks = [];
    }

    startBtn.onclick = async () => {
      const protocol = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${protocol}://${location.host}/voice/realtime`);
      socket.binaryType = "arraybuffer";

      socket.onopen = () => log("websocket opened");
      socket.onclose = () => log("websocket closed");
      socket.onerror = (event) => log("websocket error", event);
      socket.onmessage = (event) => {
        const payload = JSON.parse(event.data);
        log("server:", payload);
        if (payload.type === "response_audio_start") {
          pcmChunks = [];
          pcmSampleRate = payload.sample_rate || 16000;
        } else if (payload.type === "response_audio_chunk") {
          const raw = atob(payload.audio_base64);
          const bytes = new Uint8Array(raw.length);
          for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
          pcmChunks.push(bytes);
        } else if (payload.type === "response_audio_end") {
          if (!payload.error) playPcmChunks();
        } else if (payload.type === "response_audio") {
          playMp3Base64(payload.audio_base64);
        }
      };

      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true
        }
      });

      audioContext = new AudioContext();
      source = audioContext.createMediaStreamSource(stream);
      processor = audioContext.createScriptProcessor(4096, 1, 1);
      silentGain = audioContext.createGain();
      silentGain.gain.value = 0;

      processor.onaudioprocess = (event) => {
        if (!socket || socket.readyState !== WebSocket.OPEN) return;
        const input = event.inputBuffer.getChannelData(0);
        const downsampled = downsampleTo16k(input, audioContext.sampleRate);
        socket.send(floatToPcm16(downsampled));
      };

      source.connect(processor);
      processor.connect(silentGain);
      silentGain.connect(audioContext.destination);

      startBtn.disabled = true;
      stopBtn.disabled = false;
    };

    stopBtn.onclick = async () => {
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "flush" }));
        socket.close();
      }
      if (processor) processor.disconnect();
      if (source) source.disconnect();
      if (silentGain) silentGain.disconnect();
      if (stream) stream.getTracks().forEach(track => track.stop());
      if (audioContext) await audioContext.close();

      startBtn.disabled = false;
      stopBtn.disabled = true;
    };
  </script>
</body>
</html>
"""
