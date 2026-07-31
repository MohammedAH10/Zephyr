# Zephyr Web (Next.js)

The **Lumina VUI** — a liquid glass matrix cube (3x3x3 glass blocks, from
`stitch_zephyr_reactive_vui_orb/`) that is constantly in motion, glows, and
**expands when the LLM TTS is speaking**, reacting to:

- the **stress level of words** — the audio envelope (syllable-level
  fast-attack/slow-release follower) drives the cube's scale, glow sprite and
  glass emissive intensity
- the **sound frequency** — bass/mid/treble bands drive traveling waves
  through the block matrix, rotation speed, and magenta/cyan point-light
  balance; the spectral centroid shifts the hue (purple at low frequencies,
  cyan at high)
- while *listening*, the same analysis runs on the microphone input

## Stack

- Next.js 16 (App Router, React 19) — static-export friendly
- Three.js (bundled via npm, no CDN)
- Web Audio API (`AnalyserNode`) for real-time TTS/mic analysis
- WebSocket to the Zephyr FastAPI backend (`/voice/realtime`)

```
web/
├── app/                    # layout.jsx, page.jsx, globals.css (Lumina tokens)
├── components/
│   ├── ZephyrApp.jsx       # composition + health loop + body state class
│   ├── CubeScene.jsx       # three.js reactive matrix cube (client only)
│   ├── TopBar.jsx          # brand, backend status pill, settings
│   ├── StatusArea.jsx      # status text, transcript dialog, suggestion chips
│   ├── BottomBar.jsx       # history / listen / profile
│   ├── HistoryDrawer.jsx   # recent intelligence records
│   └── SettingsModal.jsx   # backend URL (localStorage)
├── lib/
│   ├── store.js            # tiny pub/sub store (useSyncExternalStore)
│   ├── levels.js           # envelope + band + centroid analysis
│   ├── audio.js            # AudioContext singleton, mic stream, TTS playback
│   └── voice.js            # WebSocket client, reconnect, prompt chips
└── public/fonts/           # Sora + Plus Jakarta Sans (local, offline)
```

## Run

Backend first (repo root):

```bash
python main.py        # FastAPI on 127.0.0.1:8000
```

Then:

```bash
cd web
npm install
npm run dev           # http://localhost:3000
```

Production: `npm run build && npm run start`. The UI needs no backend code
changes — the WebSocket and REST endpoints were already extended for it
(prompt messages, CORS, configurable TTS output format).

## TTS output format

The backend defaults to MP3 (`mp3_44100_128`). If playback fails to decode in
your browser, set in `../.env`:

```
ELEVENLABS_OUTPUT_FORMAT=pcm_22050
```

## Backend endpoints used

| Endpoint | Use |
| --- | --- |
| `GET /health` | status pill |
| `WS /voice/realtime` | PCM16 mic stream + `{"type":"prompt"}` text prompts + TTS responses |
| `GET /intelligence/recent` | history drawer |
