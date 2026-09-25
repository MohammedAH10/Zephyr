import asyncio
import base64
import json
import logging

from fastapi import APIRouter, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response

from app.services.groq import transcribe
from app.services.elevenlabs import text_to_speech
from app.services.realtime_voice import DirectedSpeechDecision, DirectedSpeechGate, RealtimeVad, pcm16_to_wav_bytes
from graph.agent import agent

router = APIRouter(prefix="/voice", tags=["voice"])
logger = logging.getLogger(__name__)

@router.get("/briefing-offer")
async def briefing_offer():
    result = await agent.ainvoke({"transcript": "", "intent": "", "sources": [], "response": ""})
    response_audio, media_type = await text_to_speech(result["response"])
    return Response(content=response_audio, media_type=media_type)

@router.post("/process")
async def process_audio(file: UploadFile):
    audio_bytes = await file.read()
    transcript = await transcribe(audio_bytes, file.filename or "audio.wav")
    result = await agent.ainvoke(
        {
            "transcript": transcript,
            "intent": "",
            "sources": [],
            "response": "",
        }
    )
    response_audio, media_type = await text_to_speech(result["response"])
    return Response(content=response_audio, media_type=media_type)


@router.websocket("/realtime")
async def realtime_voice(websocket: WebSocket):
    await websocket.accept()

    vad = RealtimeVad()
    directed_gate = DirectedSpeechGate()
    active_turn: dict = {"task": None}

    async def safe_send(payload: dict) -> None:
        try:
            await websocket.send_json(payload)
        except (WebSocketDisconnect, RuntimeError):
            pass

    await websocket.send_json(
        {
            "type": "ready",
            "sample_rate": vad.sample_rate,
            "frame_ms": vad.frame_ms,
            "message": "Stream PCM16 mono audio. Say 'Zephyr' to activate the assistant.",
        }
    )

    async def handle_transcript(transcript: str, directed: bool = False) -> None:
        decision = (
            directed_gate.evaluate(transcript) if not directed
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

        try:
            result = await agent.ainvoke(
                {
                    "transcript": decision.cleaned_transcript,
                    "intent": "",
                    "sources": [],
                    "response": "",
                }
            )
            response_text = result["response"]
        except Exception as exc:
            logger.exception("Agent response failed")
            await safe_send({"type": "error", "message": str(exc)})
            return

        try:
            response_audio, media_type = await text_to_speech(response_text)
        except Exception as exc:
            logger.exception("Text-to-speech failed")
            await safe_send({"type": "error", "message": str(exc)})
            return

        await safe_send(
            {
                "type": "response_text",
                "text": response_text,
            }
        )
        await safe_send(
            {
                "type": "response_audio",
                "media_type": media_type,
                "audio_base64": base64.b64encode(response_audio).decode("ascii"),
            }
        )

    async def run_turn(transcript: str, directed: bool = False) -> None:
        # runs in a background task so the main loop keeps servicing
        # websocket pings while the agent is doing slow research work
        try:
            await handle_transcript(transcript, directed)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            active_turn["task"] = None

    async def process_turn(audio_pcm: bytes, duration_ms: int, reason: str) -> None:
        if duration_ms < 250:
            await safe_send(
                {
                    "type": "ignored",
                    "reason": "too_short",
                    "duration_ms": duration_ms,
                }
            )
            return

        await safe_send(
            {
                "type": "speech_ended",
                "duration_ms": duration_ms,
                "reason": reason,
            }
        )

        wav_bytes = pcm16_to_wav_bytes(audio_pcm, vad.sample_rate)
        transcript = (await transcribe(wav_bytes, "realtime.wav")).strip()
        if active_turn["task"] is not None:
            await safe_send({"type": "ignored", "reason": "busy", "transcript": transcript})
            return
        active_turn["task"] = asyncio.create_task(run_turn(transcript, directed=False))

    try:
        while True:
            message = await websocket.receive()

            if message["type"] == "websocket.disconnect":
                break

            audio_bytes = message.get("bytes")
            text_message = message.get("text")

            if audio_bytes is not None:
                turns = vad.accept_audio(audio_bytes)
                for turn in turns:
                    await process_turn(turn.audio_pcm, turn.duration_ms, turn.reason)
                continue

            if text_message is not None:
                try:
                    payload = json.loads(text_message)
                except json.JSONDecodeError:
                    await safe_send({"type": "error", "message": "Invalid JSON text message"})
                    continue

                if payload.get("type") == "flush":
                    turn = vad.flush()
                    if turn is not None:
                        await process_turn(turn.audio_pcm, turn.duration_ms, turn.reason)
                elif payload.get("type") == "ping":
                    await safe_send({"type": "pong"})
                elif payload.get("type") == "prompt":
                    text = (payload.get("text") or "").strip()
                    if not text:
                        await safe_send({"type": "error", "message": "Prompt text is empty"})
                        continue
                    if active_turn["task"] is not None:
                        await safe_send({"type": "ignored", "reason": "busy", "transcript": text})
                        continue
                    active_turn["task"] = asyncio.create_task(run_turn(text, directed=True))
                else:
                    await safe_send(
                        {
                            "type": "error",
                            "message": f"Unsupported message type: {payload.get('type')}",
                        }
                    )
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        await safe_send({"type": "error", "message": str(exc)})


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
  <p>Click start, allow microphone access, then say: <strong>“Zephyr, what important research did you find?”</strong></p>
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
        if (payload.type === "response_audio") {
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
