import json
import re
import sqlite3
from dataclasses import dataclass


@dataclass
class FaqHit:
    faq_id: str
    topic: str
    answer_normal: str
    answer_simple: str
    score: float


BOOKING_INTENT_TOKENS = {
    "book",
    "schedule",
    "appointment",
    "reschedule",
    "change",
    "shift",
    "move",
    "cancel",
    "slot",
    "slots",
    "confirm",
    "kara",
    "karna",
    "karni",
    "badal",
    "chahiye",
}

QUESTION_CUES = {
    "how much",
    "price",
    "cost",
    "charges",
    "fee",
    "fees",
    "kitna",
    "kharcha",
    "hours",
    "timing",
    "timings",
    "open",
    "close",
    "kab",
    "kitne baje",
    "fasting",
    "khali pet",
    "khaali pet",
    "empty stomach",
    "water",
    "paani",
    "chai",
    "tea",
    "rules",
    "policy",
    "emergency",
    "chest pain",
    "ambulance",
    "chakkar",
}


def lookup_faq_cache(
    conn: sqlite3.Connection,
    transcript: str,
    has_pending_flow: bool = False,
) -> FaqHit | None:
    text = (transcript or "").lower().strip()
    if not text:
        return None

    # Emergency phrases ALWAYS trigger fast FAQ/safety response immediately
    emergency_cues = ("chest pain", "emergency", "heart attack", "ambulance", "behoosh", "trouble breathing")
    is_emergency = any(cue in text for cue in emergency_cues)

    tokens = set(re.findall(r"[a-z0-9]+", text))
    # Do not hijack an active booking/reschedule flow unless it's clearly a pure FAQ question or emergency
    if not is_emergency:
        has_question_cue = any(cue in text for cue in QUESTION_CUES) or "?" in text
        has_booking_verb = bool(tokens & {"book", "schedule", "reschedule", "cancel", "shift", "move", "confirm"})
        if has_booking_verb and not has_question_cue:
            return None
        if has_pending_flow:
            interrogative_cues = ("?", "how", "what", "when", "can i", "kitna", "kab", "kya main", "water", "paani", "tea", "chai", "rules")
            if not any(q in text for q in interrogative_cues):
                return None

    rows = conn.execute("SELECT * FROM faqs").fetchall()
    best_hit: FaqHit | None = None
    best_score = 0.0

    for row in rows:
        keywords = json.loads(row["keywords"])
        matches = 0
        for kw in keywords:
            kw_l = kw.lower()
            if " " in kw_l:
                if kw_l in text:
                    matches += 2
            elif kw_l in tokens:
                matches += 1

        if matches > 0:
            score = matches / max(1, len(keywords) * 0.25)
            if score > best_score:
                best_score = score
                best_hit = FaqHit(
                    faq_id=row["id"],
                    topic=row["topic"],
                    answer_normal=row["answer_normal"],
                    answer_simple=row["answer_simple"],
                    score=round(min(score, 1.0), 2),
                )

    if best_hit and (is_emergency or best_score >= 0.35):
        return best_hit
    return None
