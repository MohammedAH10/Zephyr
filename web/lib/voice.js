"use client";

/* Voice client: single WebSocket to /voice/realtime, mic streaming, TTS playback.
 * The message handler must never block on playback, and there must be exactly
 * one socket at a time — both were sources of the flaky behavior. */

import { AudioEngine, SAMPLE_RATE } from "./audio";
import { store, pushDialog, toast } from "./store";

const RECONNECT_BASE_MS = 1200;
const RECONNECT_MAX_MS = 10000;

let ws = null;
let listening = false;
let reconnectTimer = null;
let reconnectDelay = RECONNECT_BASE_MS;
let pendingPrompt = null;
let playSeq = 0;
/* Serialises streamed TTS chunk handling so audio is queued in order. */
let ttsChain = Promise.resolve();

function wsUrl() {
  return store.get().backendUrl.replace(/^http/, "ws") + "/voice/realtime";
}

function setPhase(phase) {
  if (store.get().phase !== phase) store.set({ phase });
}

/** Set the phase only when it actually changes; returns true if it did. */
function setPhaseIfChanged(phase) {
  if (store.get().phase === phase) return false;
  store.set({ phase });
  return true;
}

function connect() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }
  clearTimeout(reconnectTimer);
  let socket;
  try {
    socket = new WebSocket(wsUrl());
  } catch (err) {
    scheduleReconnect();
    return;
  }
  ws = socket;
  socket.binaryType = "arraybuffer";

  socket.onopen = () => {
    reconnectDelay = RECONNECT_BASE_MS;
    flushPendingPrompt();
  };

  socket.onmessage = (event) => {
    if (typeof event.data !== "string") return;
    let payload;
    try {
      payload = JSON.parse(event.data);
    } catch (_) {
      return;
    }
    handleMessage(payload);
  };

  socket.onclose = () => {
    if (ws === socket) ws = null;
    if (listening || pendingPrompt) scheduleReconnect();
  };

  socket.onerror = () => {
    try {
      socket.close();
    } catch (_) {
      /* ignore */
    }
  };
}

function scheduleReconnect() {
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(() => {
    connect();
    reconnectDelay = Math.min(reconnectDelay * 1.6, RECONNECT_MAX_MS);
  }, reconnectDelay);
}

function flushPendingPrompt() {
  if (pendingPrompt && ws && ws.readyState === WebSocket.OPEN) {
    const text = pendingPrompt;
    pendingPrompt = null;
    ws.send(JSON.stringify({ type: "prompt", text }));
  }
}

function handleMessage(payload) {
  switch (payload.type) {
    case "ready":
      break;

    case "speech_ended":
      setPhase("processing");
      break;

    case "transcript":
      pushDialog("you", payload.text);
      if (payload.accepted) {
        setPhase("processing");
      } else if (payload.reason === "no_wake_word") {
        toast("Say \u201CZephyr\u201D first to activate me");
      }
      break;

    case "ignored":
      if (payload.reason === "too_short") return;
      if (listening) setPhase("listening");
      break;

    case "response_text":
      pushDialog("zephyr", payload.text);
      break;

    case "response_audio_delta": {
      const bytes = Uint8Array.from(atob(payload.audio_base64), (c) => c.charCodeAt(0));
      setPhaseIfChanged("speaking");
      // Chained so chunks are queued in arrival order even though each push
      // awaits the audio context.
      ttsChain = ttsChain
        .then(() =>
          AudioEngine.pushTTSChunk(
            new Int16Array(bytes.buffer),
            payload.sample_rate || 22050,
            payload.index || 0
          )
        )
        .catch((err) => console.error("TTS chunk failed:", err));
      break;
    }

    case "response_audio_end": {
      ttsChain = ttsChain
        .then(() => AudioEngine.endTTSStream())
        .then(() => setPhase(listening ? "listening" : "idle"));
      break;
    }

    case "response_audio": {
      const bytes = Uint8Array.from(atob(payload.audio_base64), (c) => c.charCodeAt(0));
      setPhase("speaking");
      const seq = ++playSeq;
      AudioEngine.playTTS(bytes, payload.media_type || "audio/mpeg")
        .then(() => {
          if (seq === playSeq) setPhase(listening ? "listening" : "idle");
        })
        .catch((err) => {
          console.error("TTS playback failed:", err);
          if (seq === playSeq) {
            toast(
              "Couldn't decode TTS audio. Try setting ELEVENLABS_OUTPUT_FORMAT=pcm_22050 in .env",
              true
            );
            setPhase(listening ? "listening" : "idle");
          }
        });
      break;
    }

    case "error":
      // A failed turn can leave queued audio behind and the phase on
      // "processing", so clear both.
      AudioEngine.stopTTSStream();
      toast(payload.message || "Backend error", true);
      setPhase(listening ? "listening" : "idle");
      break;
  }
}

export async function startListening() {
  try {
    await AudioEngine.ensure();
    await AudioEngine.startMic((pcm) => {
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(pcm);
    });
    listening = true;
    setPhase("listening");
    connect();
  } catch (err) {
    console.error(err);
    toast("Microphone unavailable: " + err.message, true);
  }
}

export function stopListening() {
  listening = false;
  AudioEngine.stopMic();
  AudioEngine.stopTTS();
  if (ws && ws.readyState === WebSocket.OPEN) {
    try {
      ws.send(JSON.stringify({ type: "flush" }));
    } catch (_) {
      /* ignore */
    }
  }
  setPhase("idle");
}

export function isListening() {
  return listening;
}

export async function sendPrompt(text) {
  if (!text) return;
  await AudioEngine.ensure();
  pushDialog("you", text);
  setPhase("processing");
  pendingPrompt = text;
  connect();
  flushPendingPrompt();
}

export async function checkHealth() {
  const { backendUrl } = store.get();
  try {
    const res = await fetch(backendUrl + "/health", { signal: AbortSignal.timeout(2500) });
    if (!res.ok) throw new Error(String(res.status));
    store.set({ backend: "online" });
  } catch (_) {
    store.set({ backend: "offline" });
  }
}
