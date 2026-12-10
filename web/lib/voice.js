"use client";

/* Voice client: single WebSocket to /voice/realtime, mic streaming, TTS playback.
 * The message handler must never block on playback, and there must be exactly
 * one socket at a time — both were sources of the flaky behavior. */

import { AudioEngine } from "./audio";
import { store, pushDialog, toast } from "./store";

const RECONNECT_BASE_MS = 1200;
const RECONNECT_MAX_MS = 10000;

let ws = null;
let listening = false;
let reconnectTimer = null;
let reconnectDelay = RECONNECT_BASE_MS;
let pendingPrompt = null;
let playSeq = 0;

/* Mic gating: while Zephyr is speaking, do not send microphone audio.
 * Otherwise the assistant hears its own TTS and answers itself. */
let micMuted = false;
let pcmQueue = [];
let pcmReady = true;
let pcmStartPromise = null;

function wsUrl() {
  return store.get().backendUrl.replace(/^http/, "ws") + "/voice/realtime";
}

function setPhase(phase) {
  if (store.get().phase !== phase) store.set({ phase });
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

function base64ToBytes(audioBase64) {
  const raw = atob(audioBase64);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

function finishPlayback() {
  micMuted = false;
  pcmQueue = [];
  pcmReady = true;
  pcmStartPromise = null;
  if (ws && ws.readyState === WebSocket.OPEN) {
    try {
      ws.send(JSON.stringify({ type: "playback_done" }));
    } catch (_) {
      /* ignore */
    }
  }
  setPhase(listening ? "listening" : "idle");
}

function startPcmPlayback(sampleRate) {
  pcmQueue = [];
  pcmReady = false;
  pcmStartPromise = AudioEngine.startPCMStream(sampleRate || 16000)
    .then(() => {
      pcmReady = true;
      for (const chunk of pcmQueue) AudioEngine.pushPCM(chunk);
      pcmQueue = [];
    })
    .catch((err) => {
      console.error("PCM playback start failed:", err);
      pcmReady = true;
    });
  return pcmStartPromise;
}

function endPcmPlayback() {
  const seq = ++playSeq;
  const finish = () =>
    AudioEngine.endPCMStream()
      .then(() => {
        if (seq === playSeq) finishPlayback();
      })
      .catch((err) => {
        console.error("PCM playback failed:", err);
        if (seq === playSeq) finishPlayback();
      });

  if (pcmStartPromise) {
    pcmStartPromise.then(finish);
  } else {
    finish();
  }
}

function handleMessage(payload) {
  switch (payload.type) {
    case "ready":
      break;

    case "status":
      if (payload.state === "thinking") setPhase("processing");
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
      if (payload.reason === "too_short" || payload.reason === "no_speech") return;
      if (payload.reason === "busy") toast("Still working on the last one");
      if (listening) setPhase("listening");
      break;

    case "response_text":
      pushDialog("zephyr", payload.text);
      break;

    case "response_audio_start": {
      micMuted = true;
      AudioEngine.stopTTS();
      setPhase("speaking");
      startPcmPlayback(payload.sample_rate);
      break;
    }

    case "response_audio_chunk": {
      const bytes = base64ToBytes(payload.audio_base64 || "");
      if (!bytes.length) return;
      if (pcmReady) {
        AudioEngine.pushPCM(bytes);
      } else {
        pcmQueue.push(bytes);
      }
      break;
    }

    case "response_audio_end": {
      if (payload.error) {
        AudioEngine.stopPCMStream();
        pcmQueue = [];
        pcmReady = true;
        pcmStartPromise = null;
        finishPlayback();
        break;
      }
      endPcmPlayback();
      break;
    }

    case "response_audio": {
      micMuted = true;
      AudioEngine.stopPCMStream();
      setPhase("speaking");
      const bytes = base64ToBytes(payload.audio_base64 || "");
      const seq = ++playSeq;
      AudioEngine.playTTS(bytes, payload.media_type || "audio/mpeg")
        .then(() => {
          if (seq === playSeq) finishPlayback();
        })
        .catch((err) => {
          console.error("TTS playback failed:", err);
          if (seq === playSeq) {
            toast(
              "Couldn't decode TTS audio. Try setting ELEVENLABS_OUTPUT_FORMAT=mp3_22050_32 in .env",
              true
            );
            finishPlayback();
          }
        });
      break;
    }

    case "error":
      micMuted = false;
      pcmQueue = [];
      pcmReady = true;
      pcmStartPromise = null;
      AudioEngine.stopTTS();
      toast(payload.message || "Backend error", true);
      setPhase(listening ? "listening" : "idle");
      break;
  }
}

export async function startListening() {
  try {
    await AudioEngine.ensure();
    await AudioEngine.startMic((pcm) => {
      if (micMuted) return;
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
  micMuted = false;
  pcmQueue = [];
  pcmReady = true;
  pcmStartPromise = null;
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
  const { backendUrl, backend } = store.get();
  // Keep an established connection indicator steady during background checks,
  // but show progress on first load and while recovering from an outage.
  if (backend !== "online") store.set({ backend: "connecting" });
  try {
    const res = await fetch(backendUrl + "/health", { signal: AbortSignal.timeout(2500) });
    if (!res.ok) throw new Error(String(res.status));
    store.set({ backend: "online" });
  } catch (_) {
    store.set({ backend: "offline" });
  }
}
