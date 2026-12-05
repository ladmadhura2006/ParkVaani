"""
Layer 2: Speech-to-Text (STT), VAD Confidence & Hinglish/Noise Normalizer.

Supports Deepgram Nova-2 & Sarvam AI Saarika when API keys exist, and falls back
cleanly to browser Web Speech STT with robust Hinglish + noisy traffic transcript cleanup.
"""

from __future__ import annotations

import base64
import re
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings


@dataclass
class SttResult:
    raw_transcript: str
    normalized_transcript: str
    confidence: float
    latency_ms: int
    provider: str
    language_mix: str


NOISE_FILLERS_RE = re.compile(
    r"\b(?:uh+|um+|err+|honk+|beep+|static|noise|shor|horn|ahem|hmm+|bhaiyya|bhaiya|ji)\b",
    re.IGNORECASE,
)

PLATE_RE = re.compile(
    r"\b([A-Z]{2})[\s\-]*([0-9]{1,2})[\s\-]*([A-Z]{1,3})[\s\-]*([0-9]{3,4})\b",
    re.IGNORECASE,
)


def extract_plate(text: str) -> str | None:
    match = PLATE_RE.search(text)
    if not match:
        return None
    st, rto, series, num = match.groups()
    return f"{st.upper()}-{rto.zfill(2)}-{series.upper()}-{num}"


def normalize_hinglish_transcript(text: str) -> tuple[str, str]:
    """Normalize noisy gate speech & mixed Hinglish into clean searchable/parsable form."""
    cleaned = re.sub(r"\[(?:traffic|gate|horn|noise|static)[^\]]*\]", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    has_hinglish = bool(
        re.search(
            r"\b(kal|aaj|sham|subah|raat|baje|gaadi|gadi|park|kar|do|karo|bhai|bhaiya|"
            r"kitna|kitne|paisa|khali|hai|hain|mera|meri|chahiye|batao|galat|bina|karke|"
            r"haan|nahi|mat|band|badal|badlo|bhej|guard|security|se|ke|liye|ek)\b",
            cleaned,
            re.IGNORECASE,
        )
    )
    has_english = bool(
        re.search(
            r"\b(slot|bay|visitor|parking|ev|book|reserve|cancel|reschedule|check|available|"
            r"rule|hours|tariff|wrong|report|human|guard|pin|confirm|today|tomorrow)\b",
            cleaned,
            re.IGNORECASE,
        )
    )

    # Normalize vehicle plates inside text to canonical XX-00-XX-0000
    def _fmt_plate(m: re.Match[str]) -> str:
        return f"{m.group(1).upper()}-{m.group(2).zfill(2)}-{m.group(3).upper()}-{m.group(4)}"

    normalized = PLATE_RE.sub(_fmt_plate, cleaned)
    lang_mix = "hinglish" if (has_hinglish and has_english) else ("hindi_roman" if has_hinglish else "english")
    return normalized, lang_mix


def sarvam_language_code(language_code: str | None) -> str:
    """Map the UI language selection onto Sarvam's supported language codes."""
    code = (language_code or "").strip().lower()
    if code.startswith("en"):
        return "en-IN"
    return "hi-IN"


async def transcribe_and_normalize(
    audio_base64: str | None,
    fallback_transcript: str,
    fallback_confidence: float = 0.95,
    fallback_latency_ms: int = 72,
    language_code: str | None = None,
) -> SttResult:
    raw = fallback_transcript.strip()
    conf = fallback_confidence
    latency = fallback_latency_ms
    provider = "browser_webspeech"

    if audio_base64:
        try:
            audio_bytes = base64.b64decode(audio_base64)
            start = time.perf_counter()
            if settings.DEEPGRAM_API_KEY:
                async with httpx.AsyncClient(timeout=6.0) as client:
                    resp = await client.post(
                        "https://api.deepgram.com/v1/listen?model=nova-2&smart_format=true&language=multi",
                        headers={
                            "Authorization": f"Token {settings.DEEPGRAM_API_KEY}",
                            "Content-Type": "audio/webm",
                        },
                        content=audio_bytes,
                    )
                    if resp.status_code == 200:
                        alt = resp.json()["results"]["channels"][0]["alternatives"][0]
                        raw = alt.get("transcript") or raw
                        conf = float(alt.get("confidence", conf))
                        latency = max(1, int((time.perf_counter() - start) * 1000))
                        provider = "deepgram_nova2"
            elif settings.SARVAM_API_KEY:
                async with httpx.AsyncClient(timeout=12.0) as client:
                    resp = await client.post(
                        "https://api.sarvam.ai/speech-to-text",
                        headers={"api-subscription-key": settings.SARVAM_API_KEY},
                        files={"file": ("speech.webm", audio_bytes, "audio/webm")},
                        data={"model": "saaras:v3", "language_code": sarvam_language_code(language_code)},
                    )
                    if resp.status_code == 200:
                        raw = resp.json().get("transcript") or raw
                        conf = 0.92
                        latency = max(1, int((time.perf_counter() - start) * 1000))
                        provider = "sarvam_saaras_v3"
                    else:
                        # e.g. 402 insufficient_quota / 429 rate limit: report it instead of
                        # pretending the (empty) browser transcript is a real result.
                        provider = f"sarvam_unavailable_{resp.status_code}"
        except Exception:
            pass

    normalized, lang_mix = normalize_hinglish_transcript(raw)
    return SttResult(
        raw_transcript=raw,
        normalized_transcript=normalized,
        confidence=round(conf, 3),
        latency_ms=latency,
        provider=provider,
        language_mix=lang_mix,
    )
