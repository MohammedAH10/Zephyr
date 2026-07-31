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
      source.connect(this.analyser);
      source.connect(this.ttsGain);
      this.ttsGain.connect(this.ctx.destination);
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

  stopTTS() {
    if (this.ttsSource) {
      try {
        this.ttsSource.stop();
      } catch (_) {
        /* already stopped */
      }
      this.ttsSource = null;
    }
  },
};

export { SAMPLE_RATE };
