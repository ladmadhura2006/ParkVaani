import re
from app.schemas.sahayak import PacingState

HESITATION_PHRASES = [
    "repeat",
    "samajh nahi",
    "samajh nahin",
    "nahi samjha",
    "nahi samjhi",
    "kya bola",
    "kya kaha",
    "phir se",
    "dobara",
    "dheere",
    "slow",
    "slowly",
    "what did you say",
    "say again",
    "pardon",
    "confused",
    "haan?",
    "hain?",
]

FILLER_PATTERN = re.compile(r"\b(uh+|um+|umm+|hmm+|matlab|woh|arre|actually)\b", re.IGNORECASE)


def update_pacing_state(
    transcript: str,
    stt_confidence: float,
    pause_ms: int,
    prev_rate: float,
    prev_hesitation_score: int,
    prev_clear_streak: int,
) -> PacingState:
    text = (transcript or "").lower().strip()
    reasons: list[str] = []
    hesitation_triggered = False

    if any(phrase in text for phrase in HESITATION_PHRASES):
        hesitation_triggered = True
        reasons.append("repetition/confusion phrase detected")

    if pause_ms >= 1800:
        hesitation_triggered = True
        reasons.append(f"long pause ({pause_ms}ms)")

    if stt_confidence < 0.72:
        hesitation_triggered = True
        reasons.append(f"low STT confidence ({stt_confidence:.2f})")

    filler_count = len(FILLER_PATTERN.findall(text))
    if filler_count >= 2 or (len(text.split()) <= 2 and text in {"um", "uh", "hmm", "what", "haan", "kya"}):
        hesitation_triggered = True
        reasons.append("speech hesitation fillers")

    if hesitation_triggered:
        new_score = min(3, prev_hesitation_score + 1)
        new_clear_streak = 0
        new_rate = 0.78 if new_score >= 2 else 0.82
        label = "Extra Calm" if new_rate <= 0.78 else "Calm Slow"
        return PacingState(
            tts_rate=new_rate,
            pace_label=label,
            simplified_mode=True,
            hesitation_score=new_score,
            clear_streak=new_clear_streak,
            reason="; ".join(reasons),
        )

    # Clear, confident turn
    new_clear_streak = prev_clear_streak + 1
    if prev_rate < 1.0:
        if new_clear_streak >= 2:
            return PacingState(
                tts_rate=1.0,
                pace_label="Normal",
                simplified_mode=False,
                hesitation_score=0,
                clear_streak=new_clear_streak,
                reason="2 consecutive clear turns — smoothly restored 1.0x pace",
            )
        # Step partway back toward normal while staying calm
        return PacingState(
            tts_rate=0.90,
            pace_label="Calm Slow",
            simplified_mode=False,
            hesitation_score=max(0, prev_hesitation_score - 1),
            clear_streak=new_clear_streak,
            reason="Clear turn detected — easing pace from 0.82x toward 1.0x",
        )

    return PacingState(
        tts_rate=1.0,
        pace_label="Normal",
        simplified_mode=False,
        hesitation_score=0,
        clear_streak=new_clear_streak,
        reason="Clear speech at normal cadence",
    )


def simplify_for_senior(text: str, simplified_mode: bool) -> str:
    """Shorten and clarify sentences when hesitation/confusion was detected."""
    if not simplified_mode:
        return text
    cleaned = re.sub(r"\s+", " ", text).strip()
    # Keep at most 2 concise sentences and replace parentheticals for easier listening
    cleaned = re.sub(r"\([^)]*\)", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", cleaned) if p.strip()]
    if len(parts) > 2:
        return " ".join(parts[:2])
    return cleaned
