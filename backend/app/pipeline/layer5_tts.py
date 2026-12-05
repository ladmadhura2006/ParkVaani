"""
Layer 5: Text-to-Speech (TTS) with Real Wall-Clock Timing.
Uses Cartesia / ElevenLabs when configured, or zero-overhead browser speechSynthesis.
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.pipeline.layer1_audio import transport_registry


@dataclass
class TtsResult:
    audio_base64: str | None
    mime_type: str | None
    tts_ms: int
    provider: str
    tts_chars: int
    cost_usd: float


# Short, repeated phrases (greetings, clarifications, slot summaries) are synthesized once
# and replayed from memory. Keeps identical turns at 0 ms instead of a fresh provider call.
_TTS_CACHE: dict[tuple[str, str], tuple[str, str]] = {}
_TTS_CACHE_MAX = 64


def _cache_get(text: str, lang: str) -> tuple[str, str] | None:
    return _TTS_CACHE.get((text, lang))


def _cache_put(text: str, lang: str, audio_b64: str, mime: str) -> None:
    if len(_TTS_CACHE) >= _TTS_CACHE_MAX:
        _TTS_CACHE.pop(next(iter(_TTS_CACHE)))
    _TTS_CACHE[(text, lang)] = (audio_b64, mime)


async def synthesize_speech(session_id: str, text: str) -> TtsResult:
    tts_chars = len(text)
    stream_state = transport_registry.start_tts(session_id)

    if stream_state.cancel_event.is_set():
        transport_registry.finish_tts(session_id)
        return TtsResult(
            audio_base64=None,
            mime_type=None,
            tts_ms=0,
            provider="cancelled_barge_in",
            tts_chars=0,
            cost_usd=0.0,
        )

    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    target_lang = "hi-IN" if has_devanagari else "en-IN"

    cached = _cache_get(text, target_lang)
    if cached:
        transport_registry.finish_tts(session_id)
        return TtsResult(
            audio_base64=cached[0],
            mime_type=cached[1],
            tts_ms=0,
            provider="tts_cache_hit",
            tts_chars=tts_chars,
            cost_usd=0.0,
        )

    if settings.SARVAM_API_KEY:
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.post(
                    "https://api.sarvam.ai/text-to-speech",
                    headers={
                        "api-subscription-key": settings.SARVAM_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json={
                        "inputs": [text[:500]],
                        "target_language_code": target_lang,
                        "speaker": "priya",
                        "model": "bulbul:v3",
                        "enable_preprocessing": True,
                    },
                )
                if resp.status_code == 200 and not stream_state.cancel_event.is_set():
                    payload = resp.json()
                    audios = payload.get("audios") or []
                    if audios and isinstance(audios[0], str):
                        elapsed = int((time.perf_counter() - start) * 1000)
                        _cache_put(text, target_lang, audios[0], "audio/wav")
                        transport_registry.finish_tts(session_id)
                        return TtsResult(
                            audio_base64=audios[0],
                            mime_type="audio/wav",
                            tts_ms=elapsed,
                            provider="sarvam_bulbul_v3",
                            tts_chars=tts_chars,
                            cost_usd=round(tts_chars * 0.000012, 6),
                        )
        except Exception:
            pass

    if settings.CARTESIA_API_KEY:
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    "https://api.cartesia.ai/tts/bytes",
                    headers={
                        "X-API-Key": settings.CARTESIA_API_KEY,
                        "Cartesia-Version": "2024-06-10",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model_id": "sonic-multilingual",
                        "transcript": text,
                        "voice": {"mode": "id", "id": settings.CARTESIA_VOICE_ID},
                        "output_format": {"container": "mp3", "bit_rate": 64000, "sample_rate": 24000},
                    },
                )
                if resp.status_code == 200 and not stream_state.cancel_event.is_set():
                    elapsed = int((time.perf_counter() - start) * 1000)
                    transport_registry.finish_tts(session_id)
                    return TtsResult(
                        audio_base64=base64.b64encode(resp.content).decode("ascii"),
                        mime_type="audio/mpeg",
                        tts_ms=elapsed,
                        provider="cartesia_sonic",
                        tts_chars=tts_chars,
                        cost_usd=round(tts_chars * 0.000015, 6),
                    )
        except Exception:
            pass

    if settings.ELEVENLABS_API_KEY:
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{settings.ELEVENLABS_VOICE_ID}",
                    headers={
                        "xi-api-key": settings.ELEVENLABS_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json={"text": text, "model_id": "eleven_multilingual_v2"},
                )
                if resp.status_code == 200 and not stream_state.cancel_event.is_set():
                    elapsed = int((time.perf_counter() - start) * 1000)
                    transport_registry.finish_tts(session_id)
                    return TtsResult(
                        audio_base64=base64.b64encode(resp.content).decode("ascii"),
                        mime_type="audio/mpeg",
                        tts_ms=elapsed,
                        provider="elevenlabs_multilingual",
                        tts_chars=tts_chars,
                        cost_usd=round(tts_chars * 0.00003, 6),
                    )
        except Exception:
            pass

    transport_registry.finish_tts(session_id)
    return TtsResult(
        audio_base64=None,
        mime_type=None,
        tts_ms=0,
        provider="browser_speechSynthesis",
        tts_chars=tts_chars,
        cost_usd=0.0,
    )
