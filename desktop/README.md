# Zephyr Desktop (Tauri)

A Tauri desktop shell for the Zephyr voice AI agent. The window shows the
**Lumina VUI** — a liquid glass matrix cube (3x3x3 glass blocks) that is
constantly in motion, glows, and **expands with the TTS audio**: it reacts to
the stress level of spoken words (the audio envelope) and to the sound's
frequency distribution (bass vs treble shifts hue and light balance).

```
desktop/
├── src/                  # Frontend (plain HTML/CSS/JS + three.js, no build step)
│   ├── index.html        # AURA home screen
│   └── assets/
│       ├── app.js        # Cube scene, audio analysis, voice WebSocket client
│       ├── styles.css    # Lumina design system
│       ├── three.min.js  # Bundled locally (r125)
│       └── fonts/        # Sora, Plus Jakarta Sans (woff2, bundled locally)
├── src-tauri/            # Rust shell (minimal: ~20 lines) + config
│   ├── src/main.rs       # Window bootstrap + auto-spawns the FastAPI backend
│   ├── tauri.conf.json
│   └── icons/
├── tools/gen_icon.py     # Regenerates app icons (pure stdlib)
└── setup.sh              # One-time toolchain install
```

## Architecture

- **Tauri 2** provides the native window; the Rust code is only boilerplate.
  On startup it looks for `../.venv/bin/uvicorn` (the repo's backend venv) and
  spawns it on `127.0.0.1:8000` if it isn't already running.
- The frontend connects to the FastAPI backend over the existing
  `/voice/realtime` WebSocket (PCM16 stream, VAD, wake-word gating, TTS
  responses) plus `/health` and `/intelligence/recent`.
- **Audio reactivity:** TTS bytes are decoded and played through a Web Audio
  `AnalyserNode`. Every frame the cube reads the audio envelope
  (syllable/word stress) and frequency bands:
  - envelope → cube scale (expansion) + glow sprite + glass emissive
  - bass/mid/treble → traveling waves through the block matrix, rotation
    speed, and magenta/cyan light intensity
  - spectral centroid → hue shift (purple at low frequencies, cyan at high)
  - while *listening*, the same analysis runs on the microphone input
- Suggestion chips send a `{"type":"prompt","text":...}` message over the
  same WebSocket (supported by the backend `voice.py` handler).

## Requirements

- Rust (installed by `setup.sh`), Node >= 18, and the repo's Python venv at
  `../.venv` with the Zephyr backend installed.
- Linux system packages (webkit2gtk 4.1 etc.) — installed by `setup.sh`.

## Run (dev)

```bash
cd desktop
bash setup.sh              # one time: rustup, apt deps, npm install
npm run tauri dev
```

`tauri dev` starts a static file server for the frontend and opens the window;
the Rust shell spawns uvicorn from `../.venv` automatically.

You can also preview the UI in a plain browser before the Rust toolchain is
ready:

```bash
python3 -m http.server 1420 --directory src
# open http://localhost:1420  (run the backend separately: python main.py)
```

## TTS output format

The cube reacts to whatever audio the backend returns over the WebSocket. The
backend defaults to MP3 (`mp3_44100_128`); WebKitGTK can decode MP3 only when
gstreamer good plugins are present. If TTS playback fails to decode, set in
`../.env`:

```
ELEVENLABS_OUTPUT_FORMAT=pcm_22050
```

and the backend will wrap ElevenLabs PCM into WAV instead (always decodable).

## Packaging (production)

For a distributable bundle you must ship the Python backend alongside the app:

1. Build the backend with PyInstaller into a single binary.
2. Move it to `src-tauri/binaries/zephyr-backend-<target-triple>` and add
   `"externalBin": ["binaries/zephyr-backend"]` to `tauri.conf.json`.
3. Change `spawn_backend()` in `main.rs` to launch the sidecar
   (`tauri_plugin_shell` is a good fit here).
4. `npm run build` → produces `.deb`/`.appimage` under `src-tauri/target/release/bundle/`.
