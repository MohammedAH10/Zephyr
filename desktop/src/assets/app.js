"use strict";

/* ============================================================
   Zephyr VUI — reactive liquid glass matrix cube
   - Three.js 3x3x3 glass block matrix
   - Expands / glows with the TTS envelope (word stress) and
     shifts hue with the sound's frequency distribution
   - Real-time voice via the FastAPI /voice/realtime WebSocket
   ============================================================ */

const CONFIG = {
  backend: localStorage.getItem("zephyr.backend") || "http://127.0.0.1:8000",
  sampleRate: 16000,
  reconnectBaseMs: 1200,
  reconnectMaxMs: 10000,
};

function wsUrl() {
  return CONFIG.backend.replace(/^http/, "ws") + "/voice/realtime";
}

/* ---------------- Level analysis ---------------- */

const Levels = {
  rms: 0,
  bass: 0,
  mid: 0,
  treble: 0,
  centroid: 0,
  env: 0,
};

const BINS = {
  bass: [1, 6],      // ~43-260 Hz
  mid: [7, 46],      // ~300-2000 Hz
  treble: [47, 170], // ~2000-7400 Hz
};

function bandEnergy(freq, a, b) {
  let sum = 0;
  for (let i = a; i <= b; i++) sum += freq[i];
  return sum / ((b - a + 1) * 255);
}

function analyze(analyser, levels) {
  const freq = new Uint8Array(analyser.frequencyBinCount);
  const time = new Uint8Array(analyser.fftSize);
  analyser.getByteFrequencyData(freq);
  analyser.getByteTimeDomainData(time);

  let sum = 0;
  for (let i = 0; i < time.length; i++) {
    const v = (time[i] - 128) / 128;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / time.length);

  const bass = bandEnergy(freq, BINS.bass[0], BINS.bass[1]);
  const mid = bandEnergy(freq, BINS.mid[0], BINS.mid[1]);
  const treble = bandEnergy(freq, BINS.treble[0], BINS.treble[1]);

  let weighted = 0;
  let weightSum = 0;
  for (let i = BINS.bass[0]; i <= BINS.treble[1]; i++) {
    weighted += i * freq[i];
    weightSum += freq[i];
  }
  const centroid = weightSum > 0 ? weighted / weightSum / BINS.treble[1] : 0.5;

  const total = Math.min(1, rms * 3.2 + mid * 1.2 + bass * 0.9);
  levels.rms = rms;
  levels.bass = bass;
  levels.mid = mid;
  levels.treble = treble;
  levels.centroid = centroid;
  levels.env += (total - levels.env) * (total > levels.env ? 0.38 : 0.055);
}

/* ---------------- Audio engine ---------------- */

const AudioEngine = {
  ctx: null,
  analyser: null,
  micStream: null,
  micSource: null,
  micAnalyser: null,
  micScript: null,
  micGain: null,
  ttsSource: null,
  ttsGain: null,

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
    if (this.micScript) { this.micScript.disconnect(); this.micScript = null; }
    if (this.micSource) { this.micSource.disconnect(); this.micSource = null; }
    if (this.micGain) { this.micGain.disconnect(); this.micGain = null; }
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
  },

  downsampleTo16k(float32Samples) {
    const ratio = this.ctx.sampleRate / CONFIG.sampleRate;
    const outLen = Math.floor(float32Samples.length / ratio);
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) out[i] = float32Samples[Math.floor(i * ratio)];
    const pcm = new ArrayBuffer(outLen * 2);
    const view = new DataView(pcm);
    for (let i = 0; i < outLen; i++) {
      const s = Math.max(-1, Math.min(1, out[i]));
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return pcm;
  },

  /** Play TTS bytes through the analyser so the cube can react. */
  async playTTS(bytes, mime) {
    await this.ensure();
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
        source.disconnect();
        this.ttsSource = null;
        resolve();
      };
      source.onerror = reject;
      this.ttsSource = source;
      source.start();
    });
  },

  stopTTS() {
    if (this.ttsSource) {
      try { this.ttsSource.stop(); } catch (_) { /* already stopped */ }
      this.ttsSource = null;
    }
  },
};

/* ---------------- Three.js liquid glass matrix ---------------- */

const Cube = {
  scene: null,
  camera: null,
  renderer: null,
  group: null,
  blocks: [],
  glow: null,
  lightMagenta: null,
  lightCyan: null,
  state: "idle",
  mouse: { x: 0, y: 0 },

  init() {
    const container = document.getElementById("scene");
    const width = container.clientWidth || window.innerWidth;
    const height = container.clientHeight || window.innerHeight;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(75, width / height, 0.1, 1000);
    this.camera.position.set(0, 0, 5.2);

    this.renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    this.renderer.setSize(width, height);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.appendChild(this.renderer.domElement);

    const ambient = new THREE.AmbientLight(0xffffff, 0.5);
    this.scene.add(ambient);

    this.lightMagenta = new THREE.PointLight(0xff00ff, 1);
    this.lightMagenta.position.set(5, 5, 5);
    this.scene.add(this.lightMagenta);

    this.lightCyan = new THREE.PointLight(0x00ffff, 1);
    this.lightCyan.position.set(-5, -5, 5);
    this.scene.add(this.lightCyan);

    this.group = new THREE.Group();
    this.scene.add(this.group);

    const cubeGeo = new THREE.BoxGeometry(0.8, 0.8, 0.8);
    const pyramidGeo = new THREE.ConeGeometry(0.5, 0.8, 4);
    const prismGeo = new THREE.CylinderGeometry(0.4, 0.4, 0.8, 3);
    const geos = [cubeGeo, pyramidGeo, prismGeo];

    const spacing = 1.1;
    let i = 0;
    for (let x = -1; x <= 1; x++) {
      for (let y = -1; y <= 1; y++) {
        for (let z = -1; z <= 1; z++) {
          const material = new THREE.MeshPhongMaterial({
            color: 0xffffff,
            specular: 0xffffff,
            shininess: 110,
            transparent: true,
            opacity: 0.38,
            side: THREE.DoubleSide,
            emissive: 0x6366f1,
            emissiveIntensity: 0.15,
          });
          const mesh = new THREE.Mesh(cubeGeo, material);
          mesh.position.set(x * spacing, y * spacing, z * spacing);
          mesh.userData = {
            phase: Math.random() * Math.PI * 2,
            morphTime: Math.random() * Math.PI * 2,
            morphSpeed: 0.22 + Math.random() * 0.4,
            morphIndex: 0,
            rotSpeed: new THREE.Vector3(
              (Math.random() - 0.5) * 0.05,
              (Math.random() - 0.5) * 0.05,
              (Math.random() - 0.5) * 0.05
            ),
            baseY: y * spacing,
            baseX: x * spacing,
            baseZ: z * spacing,
            index: i++,
          };
          this.blocks.push(mesh);
          this.group.add(mesh);
        }
      }
    }
    Cube.geos = geos;

    const glowCanvas = document.createElement("canvas");
    glowCanvas.width = glowCanvas.height = 128;
    const gctx = glowCanvas.getContext("2d");
    const grad = gctx.createRadialGradient(64, 64, 4, 64, 64, 64);
    grad.addColorStop(0, "rgba(192,193,255,1)");
    grad.addColorStop(0.35, "rgba(99,102,241,0.55)");
    grad.addColorStop(1, "rgba(99,102,241,0)");
    gctx.fillStyle = grad;
    gctx.fillRect(0, 0, 128, 128);

    this.glow = new THREE.Mesh(
      new THREE.PlaneGeometry(4.6, 4.6),
      new THREE.MeshBasicMaterial({
        map: new THREE.CanvasTexture(glowCanvas),
        transparent: true,
        opacity: 0.35,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    this.glow.position.z = -1.4;
    this.scene.add(this.glow);

    window.addEventListener("resize", () => this.onResize());
    document.addEventListener("mousemove", (e) => {
      this.mouse.x = (e.clientX / window.innerWidth - 0.5) * 2;
      this.mouse.y = (e.clientY / window.innerHeight - 0.5) * 2;
    });
  },

  onResize() {
    const width = window.innerWidth;
    const height = window.innerHeight;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  },

  animate(t) {
    requestAnimationFrame((t2) => this.animate(t2));
    const time = t * 0.001;

    const speaking = this.state === "speaking";
    const listening = this.state === "listening";
    const processing = this.state === "processing";

    const L = Levels;
    const energy = speaking || listening ? L.env : 0;
    const boost = processing ? 0.3 : 0;
    const total = Math.min(1, energy + boost);

    // --- Scale: expand with the speaking envelope (word stress) ---
    const breath = 1 + Math.sin(time * 0.8) * 0.018;
    const scale = breath * (1 + total * 0.55 + (speaking ? L.treble * 0.12 : 0));
    this.group.scale.setScalar(scale);

    // --- Glow sprite: brightness follows amplitude ---
    this.glow.material.opacity = 0.28 + total * 0.55 + (speaking ? L.treble * 0.3 : 0);
    const glowScale = 1 + total * 0.8;
    this.glow.scale.setScalar(glowScale);

    // --- Hue: purple at low frequencies, cyan at high ---
    let hue = 0.76 + (L.treble - L.bass) * 0.16 + (speaking ? -0.04 : 0);
    if (processing) hue = 0.62;
    hue = Math.max(0.56, Math.min(0.86, hue));

    // --- Lights ---
    this.lightCyan.intensity = 0.8 + L.treble * 3.2 + total * 1.6;
    this.lightMagenta.intensity = 0.8 + L.bass * 3.2 + total * 1.6;

    const waveAmp = 0.1 + total * 0.55 + L.bass * 0.5;
    const waveSpeed = 5 + total * 10;
    const rotBoost = 1 + total * 6 + (processing ? 2.5 : 0);
    const jitter = L.treble * 0.05 + (processing ? 0.012 : 0);

    for (let i = 0; i < this.blocks.length; i++) {
      const b = this.blocks[i];
      const u = b.userData;

      // rotation speed follows energy; treble adds micro-jitter
      b.rotation.x += u.rotSpeed.x * rotBoost + (Math.random() - 0.5) * jitter;
      b.rotation.y += u.rotSpeed.y * rotBoost + (Math.random() - 0.5) * jitter;
      b.rotation.z += u.rotSpeed.z * rotBoost;

      // traveling wave displacement (bass + speaking stress)
      const wave =
        waveAmp *
        Math.sin(time * waveSpeed + i * 0.7) *
        Math.sin(time * 3.1 - u.baseX * 2.4 - u.baseY * 1.7 - u.baseZ * 3.1);
      b.position.x = u.baseX + wave * 0.6;
      b.position.y = u.baseY + wave + Math.sin(time * 1.3 + u.phase) * 0.04;
      b.position.z = u.baseZ + wave * 0.6;

      // glass visibility + emissive glow
      b.material.opacity = 0.3 + Math.sin(time * 1.6 + u.phase) * 0.12 + total * 0.3;
      b.material.emissiveIntensity = 0.12 + total * 1.9 + (speaking ? L.treble * 0.8 : 0);
      b.material.emissive.setHSL(hue, 0.85, 0.55);
      b.material.color.setHSL(hue, 0.75, 0.66);

      // shape morphing (kept from the AURA design)
      const cycle = Math.floor((time + u.morphTime) * u.morphSpeed) % 3;
      if (cycle !== u.morphIndex) {
        u.morphIndex = cycle;
        b.geometry = Cube.geos[cycle];
      }
    }

    // slow overall tumble; processing spins faster, speaking tilts slightly
    this.group.rotation.y += 0.003 * (processing ? 4 : 1) + total * 0.004;
    this.group.rotation.x += 0.0015 + total * 0.002;

    // subtle parallax tilt toward the mouse
    this.camera.position.x += (this.mouse.x * 0.55 - this.camera.position.x) * 0.02;
    this.camera.position.y += (this.mouse.y * 0.35 - this.camera.position.y) * 0.02;
    this.camera.lookAt(0, 0, 0);

    this.renderer.render(this.scene, this.camera);
  },
};

/* ---------------- VUI state ---------------- */

const UI = {
  statusText: document.getElementById("status-text"),
  dialog: document.getElementById("dialog"),
  dialogYou: document.getElementById("dialog-you"),
  dialogZephyr: document.getElementById("dialog-zephyr"),
  listenBtn: document.getElementById("btn-listen"),
  toast: document.getElementById("toast"),
  state: "idle",

  setState(state) {
    this.state = state;
    document.body.className = `state-${state}`;
    switch (state) {
      case "idle":
        this.statusText.textContent = "Ready. Tap the mic to begin.";
        break;
      case "listening":
        this.statusText.textContent = "I'm listening...";
        break;
      case "processing":
        this.statusText.textContent = "Thinking...";
        break;
      case "speaking":
        this.statusText.textContent = "Speaking...";
        break;
    }
    Cube.state = state;
  },

  setTranscript(text, isUser) {
    if (!text) return;
    this.dialog.classList.remove("hidden");
    const row = document.createElement("div");
    row.className = "dialog-row" + (isUser ? " you" : "");
    const tag = document.createElement("span");
    tag.className = "dialog-tag";
    tag.textContent = isUser ? "YOU" : "ZEPHYR";
    const p = document.createElement("p");
    p.className = "dialog-text";
    p.textContent = text;
    row.appendChild(tag);
    row.appendChild(p);
    this.dialog.appendChild(row);
    this.dialog.scrollTop = this.dialog.scrollHeight;
  },

  clearDialog() {
    this.dialog.classList.add("hidden");
    this.dialog.innerHTML = "";
  },

  toastShow(message, isError) {
    this.toast.textContent = message;
    this.toast.className = "toast" + (isError ? " error" : "");
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => this.toast.classList.add("hidden"), 4200);
  },
};

/* ---------------- WebSocket voice client ---------------- */

const Voice = {
  ws: null,
  listening: false,
  reconnectTimer: null,
  reconnectDelay: CONFIG.reconnectBaseMs,

  connect() {
    clearTimeout(this.reconnectTimer);
    try {
      this.ws = new WebSocket(wsUrl());
    } catch (err) {
      this.scheduleReconnect();
      return;
    }

    this.ws.binaryType = "arraybuffer";

    this.ws.onopen = () => {
      this.reconnectDelay = CONFIG.reconnectBaseMs;
    };

    this.ws.onmessage = async (event) => {
      if (typeof event.data !== "string") return;
      let payload;
      try { payload = JSON.parse(event.data); } catch (_) { return; }
      await this.handleMessage(payload);
    };

    this.ws.onclose = () => {
      if (this.listening) this.scheduleReconnect();
    };

    this.ws.onerror = () => {
      try { this.ws.close(); } catch (_) { /* ignore */ }
    };
  },

  scheduleReconnect() {
    clearTimeout(this.reconnectTimer);
    this.reconnectTimer = setTimeout(() => {
      this.connect();
      this.reconnectDelay = Math.min(this.reconnectDelay * 1.6, CONFIG.reconnectMaxMs);
    }, this.reconnectDelay);
  },

  async handleMessage(payload) {
    switch (payload.type) {
      case "ready":
        break;

      case "speech_ended":
        UI.setState("processing");
        break;

      case "transcript":
        UI.setTranscript(payload.text, true);
        if (payload.accepted) {
          UI.setState("processing");
        } else if (payload.reason === "no_wake_word") {
          UI.toastShow("Say " + "\u201CZephyr\u201D" + " first to activate me");
        }
        break;

      case "ignored":
        if (payload.reason === "too_short") return;
        if (this.listening) UI.setState("listening");
        break;

      case "response_text":
        UI.setTranscript(payload.text, false);
        break;

      case "response_audio": {
        const bytes = Uint8Array.from(atob(payload.audio_base64), (c) => c.charCodeAt(0));
        UI.setState("speaking");
        try {
          await AudioEngine.playTTS(bytes, payload.media_type || "audio/mpeg");
        } catch (err) {
          console.error("TTS playback failed:", err);
          UI.toastShow(
            "Couldn't decode TTS audio. Try setting ELEVENLABS_OUTPUT_FORMAT=pcm_22050 in .env",
            true
          );
        } finally {
          UI.setState(this.listening ? "listening" : "idle");
        }
        break;
      }

      case "error":
        UI.toastShow(payload.message || "Backend error", true);
        break;
    }
  },

  async startListening() {
    try {
      await AudioEngine.ensure();
      await AudioEngine.startMic((pcm) => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(pcm);
        }
      });
      this.listening = true;
      UI.setState("listening");
      this.connect();
    } catch (err) {
      console.error(err);
      UI.toastShow("Microphone unavailable: " + err.message, true);
    }
  },

  stopListening() {
    this.listening = false;
    AudioEngine.stopMic();
    AudioEngine.stopTTS();
    if (this.ws) {
      try { this.ws.send(JSON.stringify({ type: "flush" })); } catch (_) { /* ignore */ }
    }
    UI.setState("idle");
  },

  async sendPrompt(text) {
    if (!text) return;
    await AudioEngine.ensure();
    UI.setTranscript(text, true);
    UI.setState("processing");
    this.connect();
    const send = () => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: "prompt", text }));
        return true;
      }
      return false;
    };
    if (!send()) {
      const original = this.ws.onopen;
      this.ws.onopen = (event) => {
        if (original) original.call(this.ws, event);
        send();
      };
    }
  },
};

/* ---------------- Health check ---------------- */

const Health = {
  pill: document.getElementById("backend-status"),
  pillText: document.querySelector(".status-pill-text"),

  async check() {
    try {
      const res = await fetch(CONFIG.backend + "/health", { signal: AbortSignal.timeout(2500) });
      if (!res.ok) throw new Error(String(res.status));
      this.pill.classList.remove("offline", "connecting");
      this.pill.classList.add("online");
      this.pillText.textContent = "Backend online";
    } catch (_) {
      this.pill.classList.remove("online", "connecting");
      this.pill.classList.add("offline");
      this.pillText.textContent = "Backend offline";
    }
  },

  start() {
    this.check();
    setInterval(() => this.check(), 4000);
  },
};

/* ---------------- History drawer ---------------- */

const History = {
  drawer: document.getElementById("drawer"),
  list: document.getElementById("drawer-list"),

  async open() {
    this.drawer.classList.remove("hidden");
    this.list.innerHTML = '<div class="drawer-empty">Loading...</div>';
    try {
      const res = await fetch(CONFIG.backend + "/intelligence/recent?limit=12", {
        signal: AbortSignal.timeout(5000),
      });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      const records = data.results || [];
      if (!records.length) {
        this.list.innerHTML = '<div class="drawer-empty">No intelligence records yet. Run the loop with <b>/intelligence/run</b>.</div>';
        return;
      }
      this.list.innerHTML = "";
      for (const r of records) {
        const item = document.createElement("div");
        item.className = "drawer-item";
        const title = document.createElement("div");
        title.className = "di-title";
        title.textContent = r.title || "(untitled)";
        const meta = document.createElement("div");
        meta.className = "di-meta";
        const date = (r.published_at || r.created_at || "").slice(0, 10);
        const score = r.overall_score != null ? " \u00B7 score " + r.overall_score.toFixed(2) : "";
        meta.textContent = (r.source || "").toUpperCase() + (date ? " \u00B7 " + date : "") + score;
        item.appendChild(title);
        item.appendChild(meta);
        this.list.appendChild(item);
      }
    } catch (err) {
      this.list.innerHTML = '<div class="drawer-empty">Could not load records \u2014 backend offline?</div>';
    }
  },

  close() {
    this.drawer.classList.add("hidden");
  },
};

/* ---------------- Settings modal ---------------- */

const Settings = {
  modal: document.getElementById("settings-modal"),
  input: document.getElementById("backend-url"),

  open() {
    this.input.value = CONFIG.backend;
    this.modal.classList.remove("hidden");
  },

  close() {
    this.modal.classList.add("hidden");
  },

  save() {
    const url = this.input.value.trim().replace(/\/+$/, "");
    if (url) {
      localStorage.setItem("zephyr.backend", url);
      location.reload();
    }
  },
};

/* ---------------- Wire up ---------------- */

function wireEvents() {
  document.getElementById("btn-listen").addEventListener("click", () => {
    if (UI.state === "listening") Voice.stopListening();
    else Voice.startListening();
  });

  document.querySelectorAll(".glass-button[data-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => Voice.sendPrompt(btn.dataset.prompt));
  });

  document.getElementById("btn-settings").addEventListener("click", () => Settings.open());
  document.getElementById("btn-settings-close").addEventListener("click", () => Settings.close());
  document.getElementById("btn-backend-save").addEventListener("click", () => Settings.save());
  Settings.modal.addEventListener("click", (e) => {
    if (e.target === Settings.modal) Settings.close();
  });

  document.getElementById("btn-history").addEventListener("click", () => History.open());
  document.getElementById("btn-drawer-close").addEventListener("click", () => History.close());
  document.getElementById("btn-profile").addEventListener("click", () =>
    UI.toastShow("Profile coming soon")
  );
}

(function boot() {
  Cube.init();
  wireEvents();
  Health.start();
  Voice.connect();
  requestAnimationFrame((t) => {
    Cube.animate(t);
  });
})();

setInterval(() => {
  const analyser = UI.state === "listening" ? AudioEngine.micAnalyser : AudioEngine.analyser;
  if (UI.state === "speaking" || UI.state === "listening") {
    if (analyser) analyze(analyser, Levels);
  } else {
    Levels.env += (0 - Levels.env) * 0.04;
  }
}, 50);
