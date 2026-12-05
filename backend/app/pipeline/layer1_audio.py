"""
Layer 1: Real-Time Audio Transport, VAD & Barge-In Session Manager.

Supports:
  - Browser WebSocket bidirectional audio/transcript streaming (zero-config default)
  - Web Audio RMS energy Voice Activity Detection (VAD) for instant barge-in cancellation
  - Optional LiveKit Agents / Pipecat WebRTC room bridge when keys are configured
"""

from __future__ import annotations

import asyncio
import math
import struct
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings


@dataclass
class ActiveStreamState:
    session_id: str
    is_tts_playing: bool = False
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    barge_in_triggered: bool = False


class AudioTransportRegistry:
    """Tracks per-session TTS playback tasks so mid-sentence barge-in cancels immediately."""

    def __init__(self) -> None:
        self._sessions: dict[str, ActiveStreamState] = {}

    def get(self, session_id: str) -> ActiveStreamState:
        if session_id not in self._sessions:
            self._sessions[session_id] = ActiveStreamState(session_id=session_id)
        return self._sessions[session_id]

    def start_tts(self, session_id: str) -> ActiveStreamState:
        state = self.get(session_id)
        state.cancel_event.clear()
        state.is_tts_playing = True
        state.barge_in_triggered = False
        return state

    def finish_tts(self, session_id: str) -> None:
        state = self.get(session_id)
        state.is_tts_playing = False

    def trigger_barge_in(self, session_id: str) -> bool:
        state = self.get(session_id)
        was_playing = state.is_tts_playing
        state.is_tts_playing = False
        state.barge_in_triggered = True
        state.cancel_event.set()
        return was_playing


transport_registry = AudioTransportRegistry()


def compute_pcm16_rms_vad(pcm_bytes: bytes, threshold: float = 0.025) -> tuple[float, bool]:
    """Compute normalized RMS energy on 16-bit PCM audio frame for barge-in VAD."""
    if len(pcm_bytes) < 2:
        return 0.0, False
    sample_count = len(pcm_bytes) // 2
    samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * 2])
    mean_sq = sum((s / 32768.0) ** 2 for s in samples) / max(1, sample_count)
    rms = math.sqrt(mean_sq)
    return round(rms, 4), rms >= threshold


def get_transport_capabilities() -> dict[str, Any]:
    livekit_ready = bool(settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET)
    return {
        "active_transport": "livekit_webrtc" if livekit_ready else ("pipecat_ws" if settings.PIPECAT_ENABLED else "websocket_webaudio"),
        "livekit_configured": livekit_ready,
        "pipecat_enabled": settings.PIPECAT_ENABLED,
        "vad_mode": "rms_energy_barge_in",
        "barge_in_latency_target_ms": 50,
    }
