// Checks AudioEngine's streamed-chunk queue against a stubbed AudioContext,
// which needs no browser. Run from web/ with:  node tests/audio_queue.test.mjs
import { readFileSync } from "fs";
import { fileURLToPath } from "url";
import { dirname, join } from "path";

const here = dirname(fileURLToPath(import.meta.url));

let started = 0, stopped = 0;
globalThis.__buffers = [];
globalThis.__played = [];
class FakeSource {
  constructor(){ this.onended = null; this.buffer=null; }
  connect(){} disconnect(){}
  start(){ started++; globalThis.__played.push(this.buffer); setTimeout(() => this.onended && this.onended(), 0); }
  stop(){ stopped++; }
}
class FakeCtx {
  constructor(){ this.sampleRate=48000; this.state="running"; this.destination={}; }
  createAnalyser(){ return { connect(){} }; }
  createGain(){ return { gain:{value:1}, connect(){}, disconnect(){} }; }
  createBuffer(ch, frames, rate){
    const data = new Float32Array(frames);
    const b = { getChannelData: () => data, length: frames, sampleRate: rate, _data: data };
    globalThis.__buffers.push(b);
    return b;
  }
  createBufferSource(){ return new FakeSource(); }
}
globalThis.AudioContext = FakeCtx;
globalThis.window = { localStorage: { getItem: () => null } };

const src = readFileSync(join(here, "..", "lib", "audio.js"), "utf8")
  .replace('"use client";', '')
  .replace(/^import .*$/gm, "")
  .replace(/export /g, "");
const mod = await import("data:text/javascript," + encodeURIComponent(
  src + "\nexport { AudioEngine };"
));
const A = mod.AudioEngine;

let pass = 0, fail = 0;
const check = (n, c, x="") => { console.log(`${c?"PASS":"FAIL"}  ${n}${x?"  "+x:""}`); c?pass++:fail++; };

const pcm = (n, v=1000) => new Int16Array(n).fill(v);

// 1+2. chunks all get played, and endTTSStream resolves only once drained
await A.pushTTSChunk(pcm(1000), 22050, 0);
await A.pushTTSChunk(pcm(1000), 22050, 1);
await A.pushTTSChunk(pcm(1000), 22050, 2);
let resolved = false;
const done = A.endTTSStream().then(() => { resolved = true; });
await done;
check("three chunks all played", globalThis.__played.length === 3, `played=${globalThis.__played.length}`);
check("endTTSStream resolves after playback", resolved && A.streamQueue.length === 0);

// 3. sample conversion: Int16 -> Float32 in [-1,1]
await A.pushTTSChunk(new Int16Array([32767, -32768, 0]), 22050, 0);
await A.endTTSStream();
const buf = globalThis.__buffers[globalThis.__buffers.length-1];
check("pcm scales into [-1,1]", Math.abs(buf._data[0]-0.99997) < 1e-4 && buf._data[1] === -1 && buf._data[2] === 0,
      `[${buf._data[0].toFixed(5)}, ${buf._data[1]}, ${buf._data[2]}]`);

// 4. a new utterance supersedes audio left over from the previous one
const stale = { stale: true };
A.streamQueue.push(stale);
await A.pushTTSChunk(pcm(10), 22050, 0);   // index 0 = new utterance
await A.endTTSStream();
check("stale queued audio never played", !globalThis.__played.includes(stale));
A.stopTTSStream();

// 5. stopTTSStream resolves pending waiters (no stuck turn)
let r5 = false;
A.endTTSStream().then(() => { r5 = true; });
A.stopTTSStream();
await new Promise(r => setTimeout(r, 5));
check("stopTTSStream releases waiters", r5);

// 6. empty chunk is ignored
const before = started;
const ok = await A.pushTTSChunk(new Int16Array(0), 22050, 0);
check("empty chunk rejected", ok === false && started === before);

// 7. full stopTTS also stops the stream
await A.pushTTSChunk(pcm(500), 22050, 0);
A.stopTTS();
check("stopTTS clears the stream", A.streamSource === null && A.streamQueue.length === 0);

// 8. a new reply cuts off audio still playing from the previous one
await A.pushTTSChunk(pcm(200000), 22050, 0);   // long chunk, starts playing
const longBuf = A.streamSource && A.streamSource.buffer;
const wasPlaying = A.streamSource !== null;
await A.pushTTSChunk(pcm(50), 22050, 0);        // new utterance cuts in
const nowPlaying = A.streamSource && A.streamSource.buffer;
check("new reply supersedes playing audio",
      wasPlaying && nowPlaying !== longBuf && nowPlaying && nowPlaying.length === 50,
      `now=${nowPlaying && nowPlaying.length}`);
A.stopTTSStream();

console.log(fail ? `\n${fail} failed` : `\nall ${pass} passed`);
process.exit(fail ? 1 : 0);
