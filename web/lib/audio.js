"use client";

/* Singleton audio engine: one AudioContext, shared analyser for TTS
 * playback, a separate mic analyser, and PCM16 streaming to the backend. */

import { store } from "./store";

const SAMPLE_RATE = 16000;

export const AudioEngine = {
  ctx: null,
  analyser: null,
  micStream: null,
  micSource: null,
  micAnalyser: null,
  micScript: null,
  micGain: null,
  ttsSource: null,
  ttsGain: null,
  ttsToken: 0,
  pcmSources: new Set(),
  pcmNextTime: 0,
  pcmSampleRate: 16000,
  pcmStreamActive: false,
  pcmEndResolve: null,

  // Streamed playback: chunks are queued and played back to back, so speech
  // starts before the whole reply has arrived.
  streamQueue: [],
  streamSource: null,
  streamToken: 0,
  streamWaiters: [],
  streamOpen: false,

  async ensure() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 1024;
      this.analyser.smoothingTimeConstant = 0.6;
      this.analyser.connect(this.ctx.destination);
      this.micAnalyser = this.ctx.createAnalyser();
      this.micAnalyser.fftSize = 1024;
      this.micAnalyser.smoothingTimeConstant = 0.6;
      this.ttsGain = this.ctx.createGain();
      this.ttsGain.gain.value = 1;
    }
    if (this.ctx.state === "suspended") await this.ctx.resume();
  },

  async startMic(onPcm16) {
    if (this.micStream) return;
    await this.ensure();
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.micStream = stream;
    this.micSource = this.ctx.createMediaStreamSource(stream);
    this.micSource.connect(this.micAnalyser);

    this.micGain = this.ctx.createGain();
    this.micGain.gain.value = 0;
    this.micScript = this.ctx.createScriptProcessor(4096, 1, 1);
    this.micScript.onaudioprocess = (event) => {
      const input = event.inputBuffer.getChannelData(0);
      onPcm16(this.downsampleTo16k(input));
    };
    this.micSource.connect(this.micScript);
    this.micScript.connect(this.micGain);
    this.micGain.connect(this.ctx.destination);
  },

  stopMic() {
    if (this.micScript) {
      this.micScript.disconnect();
      this.micScript = null;
    }
    if (this.micSource) {
      this.micSource.disconnect();
      this.micSource = null;
    }
    if (this.micGain) {
      this.micGain.disconnect();
      this.micGain = null;
    }
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
  },

  downsampleTo16k(float32Samples) {
    const ratio = this.ctx.sampleRate / SAMPLE_RATE;
    const block = Math.round(ratio);
    const outLen = Math.floor(float32Samples.length / ratio);
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const start = Math.floor(i * ratio);
      let sum = 0;
      const end = Math.min(start + block, float32Samples.length);
      for (let j = start; j < end; j++) sum += float32Samples[j];
      out[i] = sum / (end - start);
    }
    const pcm = new ArrayBuffer(outLen * 2);
    const view = new DataView(pcm);
    for (let i = 0; i < outLen; i++) {
      const s = Math.max(-1, Math.min(1, out[i]));
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return pcm;
  },

  /** Play TTS bytes through the analyser so the cube can react.
   *  Interrupts any playback currently running. */
  async playTTS(bytes, mime) {
    await this.ensure();
    this.stopTTS();
    const token = ++this.ttsToken;
    const blob = new Blob([bytes], { type: mime });
    const arrayBuf = await blob.arrayBuffer();
    const audioBuf = await this.ctx.decodeAudioData(arrayBuf);

    return new Promise((resolve, reject) => {
      const source = this.ctx.createBufferSource();
      source.buffer = audioBuf;
      // The analyser is already connected to the destination. Connecting
      // the source to it both plays the audio and drives the visualiser.
      source.connect(this.analyser);
      source.onended = () => {
        if (token !== this.ttsToken) return;
        source.disconnect();
        this.ttsSource = null;
        resolve();
      };
      source.onerror = () => {
        if (token !== this.ttsToken) return;
        source.disconnect();
        this.ttsSource = null;
        reject(new Error("TTS decode failed"));
      };
      this.ttsSource = source;
      source.start();
    });
  },

  /** Start a streaming PCM16 playback session (raw little-endian mono). */
  async startPCMStream(sampleRate) {
    await this.ensure();
    this.stopPCMStream();
    this.pcmStreamActive = true;
    this.pcmSampleRate = sampleRate || 16000;
    this.pcmNextTime = this.ctx.currentTime + 0.04;
  },

  /** Queue one PCM16 chunk behind the previously scheduled chunk. */
  pushPCM(bytes) {
    if (!this.pcmStreamActive || !this.ctx || !bytes || bytes.length < 2) return;

    const sampleCount = Math.floor(bytes.length / 2);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const buffer = this.ctx.createBuffer(1, sampleCount, this.pcmSampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < sampleCount; i++) {
      data[i] = view.getInt16(i * 2, true) / 32768;
    }

    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    // The analyser is already connected to the destination, so this both
    // plays the audio and drives the cube visualiser.
    source.connect(this.analyser);

    const startAt = Math.max(this.ctx.currentTime + 0.02, this.pcmNextTime);
    source.start(startAt);
    this.pcmNextTime = startAt + buffer.duration;
    this.pcmSources.add(source);
    source.onended = () => {
      this.pcmSources.delete(source);
      try {
        source.disconnect();
      } catch (_) {
        /* already disconnected */
      }
      this.maybeFinishPCM();
    };
  },

  /** Mark the stream complete and resolve when the queued audio has played. */
  endPCMStream() {
    this.pcmStreamActive = false;
    return new Promise((resolve) => {
      this.pcmEndResolve = resolve;
      this.maybeFinishPCM();
    });
  },

  maybeFinishPCM() {
    if (!this.pcmStreamActive && this.pcmSources.size === 0 && this.pcmEndResolve) {
      const resolve = this.pcmEndResolve;
      this.pcmEndResolve = null;
      resolve();
    }
  },

  stopPCMStream() {
    this.pcmStreamActive = false;
    this.pcmEndResolve = null;
    for (const source of this.pcmSources) {
      try {
        source.stop();
      } catch (_) {
        /* already stopped */
      }
      try {
        source.disconnect();
      } catch (_) {
        /* already disconnected */
      }
    }
    this.pcmSources.clear();
    this.pcmNextTime = 0;
  },

  stopTTS() {
    this.stopPCMStream();
    if (this.ttsSource) {
      try {
        this.ttsSource.stop();
      } catch (_) {
        /* already stopped */
      }
      this.ttsSource = null;
    }
    this.stopTTSStream();
  },

  /** Queue a chunk of raw PCM16 mono audio and start playing it if idle.
   *  `index` is the chunk's position in the reply; 0 means a new utterance is
   *  starting, so anything still queued or playing from the last one is cut.
   *  Returns false when the chunk is unusable. */
  async pushTTSChunk(samples, sampleRate, index = 0) {
    await this.ensure();
    if (!samples || !samples.length) return false;

    if (index === 0) this._resetStream();
    this.streamOpen = true;

    const frames = samples.length;
    const buffer = this.ctx.createBuffer(1, frames, sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < frames; i++) data[i] = samples[i] / 32768;
    this.streamQueue.push(buffer);

    if (!this.streamSource) this._drainStream();
    return true;
  },

  /** Resolve once every queued chunk has finished playing. */
  endTTSStream() {
    return new Promise((resolve) => {
      this.streamWaiters.push(resolve);
      this._settleStream();
    });
  },

  _drainStream() {
    const buffer = this.streamQueue.shift();
    if (!buffer) {
      this._settleStream();
      return;
    }
    const token = ++this.streamToken;
    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.analyser);
    source.connect(this.ttsGain);
    source.onended = () => {
      if (token !== this.streamToken) return;
      source.disconnect();
      this.streamSource = null;
      this._drainStream();
    };
    this.streamSource = source;
    source.start();
  },

  _settleStream() {
    if (this.streamSource || this.streamQueue.length) return;
    this.streamOpen = false;
    const waiters = this.streamWaiters.splice(0);
    waiters.forEach((resolve) => resolve());
  },

  _resetStream() {
    this.streamToken++;
    if (this.streamSource) {
      try {
        this.streamSource.onended = null;
        this.streamSource.stop();
      } catch (_) {
        /* already stopped */
      }
      this.streamSource.disconnect();
      this.streamSource = null;
    }
    this.streamQueue.length = 0;
    this.streamWaiters.length = 0;
  },

  stopTTSStream() {
    this._resetStream();
    this._settleStream();
  },
};

export { SAMPLE_RATE };
