/* Smoke test for desktop/src/assets/app.js: boots the app with
 * stubbed DOM/THREE/Audio APIs and reports runtime errors. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..", "src");

// --- read files ---
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const appJs = fs.readFileSync(path.join(root, "assets", "app.js"), "utf8");

// --- collect element ids from html ---
const ids = [...html.matchAll(/id="([^"]+)"/g)].map((m) => m[1]);

function makeEl(id) {
  return {
    id,
    className: "",
    textContent: "",
    innerHTML: "",
    style: {},
    dataset: {},
    children: [],
    classList: {
      add: () => {},
      remove: () => {},
      contains: () => false,
    },
    appendChild: () => {},
    addEventListener: () => {},
    querySelector: () => makeEl("child"),
    querySelectorAll: () => [],
    scrollTop: 0,
    scrollHeight: 0,
  };
}

const elements = new Map(ids.map((id) => [id, makeEl(id)]));
elements.get("btn-listen").dataset = {};

// --- three.js auto-stub via Proxy ---
function autoStub() {
  return new Proxy(function () {}, {
    construct() {
      return autoObj();
    },
    apply() {
      return autoObj();
    },
    get(_t, prop) {
      if (prop === Symbol.toPrimitive) return () => 0;
      return autoStubValue(prop);
    },
  });
}
function autoObj() {
  return new Proxy(
    {},
    {
      get(_t, prop) {
        if (prop === Symbol.toPrimitive) return () => 0;
        return autoStubValue(prop);
      },
      set() {
        return true;
      },
    }
  );
}
function autoStubValue(prop) {
  if (prop === "PI") return Math.PI;
  if (prop === "DoubleSide" || prop === "AdditiveBlending") return 1;
  return autoStub();
}
const THREE = new Proxy(
  {},
  {
    get(_t, prop) {
      if (prop === "Math") return Math;
      return autoStub();
    },
  }
);

// --- audio stub ---
function audioNodeStub() {
  return {
    fftSize: 1024,
    frequencyBinCount: 512,
    smoothingTimeConstant: 0.6,
    sampleRate: 44100,
    state: "running",
    connect: () => {},
    disconnect: () => {},
    start: () => {},
    stop: () => {},
    addEventListener: () => {},
    getByteFrequencyData: (arr) => arr.fill(40),
    getByteTimeDomainData: (arr) => arr.fill(128),
  };
}
const AudioContext = function () {
  const node = audioNodeStub();
  return {
    sampleRate: 44100,
    state: "running",
    destination: node,
    createAnalyser: () => audioNodeStub(),
    createGain: () => audioNodeStub(),
    createBufferSource: () => audioNodeStub(),
    createScriptProcessor: () => ({
      ...audioNodeStub(),
      onaudioprocess: null,
    }),
    createMediaStreamSource: () => audioNodeStub(),
    resume: () => Promise.resolve(),
    decodeAudioData: () => Promise.resolve({ getChannelData: () => new Float32Array(16) }),
    close: () => Promise.resolve(),
  };
};

// --- WebSocket stub ---
class FakeWebSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 1;
    this.binaryType = "";
    this.sent = [];
    setTimeout(() => this.onopen && this.onopen(), 0);
  }
  send(data) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
    this.onclose && this.onclose();
  }
}
FakeWebSocket.OPEN = 1;

// --- DOM stub ---
const documentStub = {
  getElementById: (id) => elements.get(id) || makeEl(id),
  querySelector: (sel) => makeEl("sel:" + sel),
  querySelectorAll: (sel) => {
    if (sel.includes("data-prompt")) return [];
    return [];
  },
  createElement: (tag) => {
    const el = makeEl("created-" + tag);
    if (tag === "canvas") {
      el.getContext = () => ({
        createRadialGradient: () => ({
          addColorStop: () => {},
        }),
        fillRect: () => {},
        fillStyle: "",
      });
    }
    return el;
  },
  addEventListener: () => {},
  body: makeEl("body"),
  documentElement: makeEl("html"),
};

// --- globals ---
const rafQueue = [];
const globalStubs = {
  console,
  setTimeout,
  clearTimeout,
  setInterval: () => 1,
  clearInterval: () => {},
  requestAnimationFrame: (cb) => {
    rafQueue.push(cb);
    return rafQueue.length;
  },
  localStorage: { getItem: () => null, setItem: () => {} },
  location: { reload: () => {} },
  navigator: {
    mediaDevices: { getUserMedia: () => Promise.reject(new Error("no mic in test")) },
  },
  fetch: () =>
    Promise.resolve({
      ok: true,
      json: () => Promise.resolve({ results: [] }),
    }),
  AbortSignal: { timeout: () => ({}) },
  atob: (s) => Buffer.from(s, "base64").toString("binary"),
  WebSocket: FakeWebSocket,
  AudioContext,
  THREE,
  Blob: class Blob {
    constructor(parts, opts) {
      this._p = parts;
      this._o = opts;
    }
    arrayBuffer() {
      return Promise.resolve(new ArrayBuffer(8));
    }
  },
  Uint8Array,
  Float32Array,
  DataView,
  ArrayBuffer,
  Math,
};

documentStub.addEventListener("mousemove", () => {});
globalStubs.document = documentStub;
globalStubs.window = {
  addEventListener: () => {},
  innerWidth: 1280,
  innerHeight: 800,
  devicePixelRatio: 1,
};

const sandbox = vm.createContext(globalStubs);
const errors = [];

try {
  vm.runInContext(appJs, sandbox, { filename: "app.js" });
  console.log("boot: OK (no top-level exceptions)");
} catch (err) {
  errors.push("boot error: " + err.stack);
}

// tick a few animation frames
for (let i = 0; i < 3; i++) {
  const cbs = rafQueue.splice(0);
  for (const cb of cbs) {
    try {
      cb(i * 16.7);
    } catch (err) {
      errors.push("raf tick error: " + err.stack);
    }
  }
}

// exercise message handlers indirectly via timers? Not reachable; rely on ticks.

if (errors.length) {
  console.error("FAILED:\n" + errors.join("\n\n"));
  process.exit(1);
}
console.log("animate ticks: OK (3 frames rendered with stubs)");
console.log("elements referenced by id:", ids.length);
console.log("ALL CHECKS PASSED");
