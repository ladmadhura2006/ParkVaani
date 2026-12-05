# ParkVaani — Parking Slot & Vehicle Entry Voice Agent

**ParkVaani** is a full-stack real-time English + Hinglish AI Voice Agent fulfilling **PS-01 · AI Voice Agent (Understand · Act · Verify · Recover · Improve)** with a bright light/white workspace (`#F8FAFC` / `#FFFFFF` / `#0F172A` / `1px solid #E2E8F0`), a context-aware translucent-veil background photo slideshow, scannable **Digital QR Gate Pass**, real SQLite transactions, MCP tool integration, and a collapsible **Judge X-Ray & Metrics Drawer**.

---

## Directory Structure

```text
ParkVaani/
├── .env.example
├── README.md
├── mcp_server/
│   ├── __init__.py
│   └── server.py                   # MCP JSON-RPC 2.0 server (mcp_gate_anpr_lookup, mcp_security_dispatch)
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI entrypoint + SQLite lifespan initialization
│   │   ├── core/config.py          # Config + optional Gemini / Deepgram / Cartesia / DB settings
│   │   ├── db/
│   │   │   ├── schema.sql          # accounts, slots, appointments, knowledge_base, call_turns, security_events
│   │   │   └── database.py         # Clean initial state: accounts, A1-B4 available slots, KB policies
│   │   ├── schemas/parkvaani.py
│   │   ├── pipeline/
│   │   │   ├── layer1_audio.py     # WebSocket audio/VAD & barge-in session registry
│   │   │   ├── layer2_stt.py       # STT + Hinglish/number-plate normalizer
│   │   │   ├── layer3_router.py    # Bilingual EN/Hinglish orchestrator, ownership guardrails & optional Gemini
│   │   │   ├── layer4_tools.py     # Atomic SQLite booking, KB lookup, wrong-parking, chaos & MCP bridge
│   │   │   ├── layer5_tts.py       # Streaming TTS / browser speechSynthesis
│   │   │   └── layer6_telemetry.py # Real wall-clock ms, token/char counts & Cost per Resolved Call
│   │   └── routers/parkvaani.py    # REST + WebSocket + MCP + /api/scenarios/run + /api/pass/share
│   └── tests/test_parkvaani.py     # Automated tests for empty state, 7 live experiences & all 10 scenarios
└── frontend/
    ├── public/scenes/              # 4 curated parking/entry/EV/security scenes
    ├── types/parkvaani.ts
    ├── lib/api.ts
    ├── components/parkvaani/
    │   ├── light-slideshow.tsx     # Context-aware crossfade background with light translucent veil
    │   ├── qr-gate-pass.tsx        # Digital QR Gate Pass + WhatsApp dispatch button
    │   └── judge-drawer.tsx        # Judge X-Ray & Metrics Drawer (10 Scenarios, Chaos, MCP, Timings)
    └── app/
        ├── globals.css
        ├── layout.tsx
        └── page.tsx                # 2-column light workspace (zero semicircles/orbs/dummy data)
```

---

## Hands-Free Full-Duplex Voice Pipeline

- **Continuous Listening**: Clicking **Start Call** opens a continuous `SpeechRecognition` (`en-IN`) session that stays active across turns without push-to-talk or repeated microphone clicks.
- **Automatic Barge-In**: Speaking while ParkVaani is talking immediately cancels `speechSynthesis` / audio playback, marks the interrupted assistant turn, notifies `/api/interrupt`, and captures the new utterance.
- **Status & Fallbacks**: Displays live `Ready`, `Listening`, `Processing`, `Speaking`, `Interrupted`, `Human Handoff Requested`, and `Ended` states, with duplicate-transcript suppression, microphone permission/capture error reporting, and a text input fallback.

---

## Prerequisites

- **Python 3.11+**
- **Node.js 18+** & `npm`
- **Google Chrome** or **Microsoft Edge** (recommended for Web Speech API voice input/output)

---

## Quick Start

### 1. Clone & Configure Environment
```bash
git clone <your-repo-url>
cd ParkVaani
```
Optionally copy `.env.example` to `.env` in `backend/` if you want to configure external API keys (the app works out-of-the-box with local SQLite and browser Web Speech API).

### 2. Install & Start Backend (Port `8000`)
```bash
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

### 3. Install & Start Frontend (Port `3000`)
In a new terminal:
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:3000** in Chrome or Edge.

### 4. Run Automated Verification Tests
```bash
cd backend
python -m unittest tests/test_parkvaani.py -v
```
