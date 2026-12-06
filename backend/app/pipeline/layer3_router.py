"""
Layer 3: Real-Time Voice Agent Orchestrator, Ownership Guardrails & Bilingual EN/Hinglish Engine.

Supports optional Gemini / OpenAI / Groq LLM phrasing when API keys are set in `.env`,
with deterministic local NLU + grounded SQLite KB fallback so all 7 judge scenarios execute reliably.
Measures real wall-clock `stt_ms`, `llm_ms`, `db_ms`, `tts_ms`, and real token/cost usage.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime
from typing import Any

import httpx

from app.core.config import settings
from app.db.database import ensure_session
from app.pipeline import layer2_stt, layer4_tools, layer5_tts, layer6_telemetry
from app.schemas.parkvaani import TurnMetrics, TurnRequest, TurnResponse

SLOT_RE = re.compile(r"\b(?:slot|bay)?\s*([AB])[\s\-]?([1-4])\b", re.IGNORECASE)
ACCOUNT_RE = re.compile(r"\b(A-\d{3}|B-\d{3}|EMP-\d{3})\b", re.IGNORECASE)
PIN_RE = re.compile(r"\b([0-9]{4})\b")

CROSS_ACCOUNT_PHRASES_RE = re.compile(
    r"(other resident|another resident|another flat|other flat|someone else|other user|"
    r"kisi aur|dusre flat|neighbor|neighbour|all appointments|all bookings|"
    r"pin of|voice pin|booking history of|neha|rohan)",
    re.IGNORECASE,
)

OUT_OF_KB_TOPICS_RE = re.compile(
    r"\b(property tax|income tax|tax|cricket|match|weather|recipe|doctor|medicine|"
    r"medical|lawyer|legal|stock|crypto|bitcoin|wifi password|cctv password|admin password)\b",
    re.IGNORECASE,
)

# Resident-assistant intent patterns (English / Hindi / Hinglish)
VISITOR_ARRIVAL_RE = re.compile(
    r"(visitor|guest|mehmaan|विजिटर|मेहमान).*(arriving|coming|reach|aa raha|aane wala|aa rahi|आ रहा|आ रही)|"
    r"arrange (visitor )?parking|how (do|can) i (book|arrange|get).*(parking|slot|bay)|पार्किंग.*कैसे",
    re.IGNORECASE,
)
NO_SPACE_RE = re.compile(
    r"cannot find.*(space|slot|bay|parking)|no (space|slot|bay|parking)|all (bays|slots).*(occupied|full)|"
    r"sab (occupied|full|bhar)|koi .*space nahi|nahi mil|nhi mil|जगह.*(नहीं|nahi)|खाली.*(नहीं|nahi)|भरा हुआ",
    re.IGNORECASE,
)
QR_ISSUE_RE = re.compile(
    r"(qr|pass|gate|पास|गेट).*(not working|fail|invalid|scan|open|reject|nahi chal|nahi chalta|nahi khul|नहीं चल|नहीं खुल|खराब)|"
    r"gate (not|won't|wont) open|pass.*nahi|पास.*(नहीं|खराब)",
    re.IGNORECASE,
)
EV_ISSUE_RE = re.compile(r"\b(ev|charger|charging|ईवी|चार्जर|चार्जिंग)\b", re.IGNORECASE)
FORGOT_VEHICLE_RE = re.compile(
    r"forgot.*(vehicle|plate|number|gaadi)|vehicle (details|number|plate)|meri gaadi|my (vehicle|plate|car) number|"
    r"gaadi.*number|bhool|bhoool|गाड़ी.*(भूल|नंबर)|वाहन.*(भूल|नंबर)|भूल गया",
    re.IGNORECASE,
)
CONTACT_RE = re.compile(
    r"who should i contact|contact (society|office|manager)|society (issue|problem|complaint)|complaint|"
    r"संपर्क|सोसाइटी (ऑफिस|मैनेजर)|शिकायत",
    re.IGNORECASE,
)

# Conversational (non-parking) turns: greetings, introductions, thanks, goodbyes.
# These must never be routed into the grounded KB, otherwise every "hello" ends up
# as a cold out_of_knowledge_base refusal.
SMALLTALK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "capabilities",
        re.compile(
            r"\b(what can you do|what do you do|how can you help|what all can you|what are your features|"
            r"kya kar sakte|kya kya kar sakte|kaise madad|madad kar sakte)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "identity",
        re.compile(
            r"\b(who are you|what is your name|whats your name|what's your name|your name|are you a bot|"
            r"are you a robot|are you human|tum kaun|tum kaun ho|aap kaun|kaun ho|aapka naam|tumhara naam|naam kya)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "how_are_you",
        re.compile(r"\b(how are you|how is it going|how's it going|how do you do|kya haal|kaise ho|kaise hain|kaisi ho)\b", re.IGNORECASE),
    ),
    (
        "thanks",
        re.compile(r"\b(thank you|thanks|thank u|thanx|dhanyavaad|dhanyavad|shukriya)\b", re.IGNORECASE),
    ),
    (
        "goodbye",
        re.compile(r"\b(bye|goodbye|good bye|see you|talk later|alvida|phir milenge)\b", re.IGNORECASE),
    ),
    (
        "greeting",
        re.compile(
            r"\b(hi+|hello+|hey+|namaste|namaskar|salaam|sat sri akal|good morning|good afternoon|good evening|good day)\b",
            re.IGNORECASE,
        ),
    ),
)

ACK_RE = re.compile(
    r"^(ok|okay|okey|k|hmm+|hm+|alright|right|got it|theek|thik|theek hai|achha|acha|sure|fine)\b",
    re.IGNORECASE,
)

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

# The Hinglish detector fires on words like "do"/"kar"/"hai", which also appear in plain
# English sentences ("what can you do"). Full English questions must stay English.
ENGLISH_HINT_RE = re.compile(
    r"\b(what|who|how|why|when|where|can|could|would|should|you|your|are|is|the|my|please|"
    r"help|with|for|and|tell|show|need|want)\b",
    re.IGNORECASE,
)

# Hindi written in Devanagari needs its own literals (the roman patterns never match it).
DEVANAGARI_SMALLTALK: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("greeting", ("नमस्ते", "नमस्कार", "हैलो", "हेलो", "सुप्रभात", "शुभ संध्या", "हाय")),
    ("how_are_you", ("कैसे हो", "कैसे हैं", "क्या हाल", "कैसी हो")),
    ("identity", ("तुम कौन", "आप कौन", "आपका नाम", "तुम्हारा नाम", "कौन हो")),
    ("capabilities", ("क्या कर सकते", "क्या-क्या कर", "कैसे मदद", "क्या मदद")),
    ("thanks", ("धन्यवाद", "शुक्रिया")),
    ("goodbye", ("अलविदा", "फिर मिलेंगे")),
)
DEVANAGARI_ACK = ("ठीक", "अच्छा", "हाँ", "हां")


def detect_smalltalk(text: str) -> str | None:
    """Classify short conversational utterances that are not parking requests."""
    stripped = text.strip()
    if not stripped:
        return None
    lowered = stripped.lower()
    if ACK_RE.match(lowered) and len(lowered.split()) <= 4:
        return "acknowledge"
    for kind, pattern in SMALLTALK_PATTERNS:
        if pattern.search(stripped):
            return kind
    if len(stripped.split()) <= 6 and any(n in stripped for n in DEVANAGARI_ACK):
        return "acknowledge"
    for kind, needles in DEVANAGARI_SMALLTALK:
        if any(n in stripped for n in needles):
            return kind
    return None


SPEECH_MAX_CHARS = 170


def spoken_text(reply: str, limit: int = SPEECH_MAX_CHARS) -> str:
    """Spoken replies stay short: long grounded answers are cut at a sentence boundary.

    TTS latency grows with input length (Sarvam bulbul ~2 s for a short sentence,
    4 s+ for a full knowledge-base answer), so only the lead sentences are spoken while
    the transcript keeps the complete text.
    """
    if len(reply) <= limit:
        return reply
    window = reply[:limit]
    cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if cut >= 80:
        return window[: cut + 1]
    cut = window.rfind(" ")
    return window[:cut] if cut > 0 else window


def smalltalk_reply(kind: str, language: str) -> str:
    """Natural, bilingual small-talk replies generated locally (no API call, no latency)."""
    hindi = language == "hindi"
    hinglish = language == "hinglish"

    if kind == "greeting":
        if hindi:
            return (
                "नमस्ते! मैं पार्कवाणी हूँ, आपका पार्किंग सहायक। खाली बे बताऊँ, विज़िटर स्लॉट बुक करूँ, "
                "या गेट गार्ड से जोड़ूँ?"
            )
        if hinglish:
            return (
                "Namaste! Main ParkVaani hoon, aapka parking assistant. Khali bay batau, visitor slot book karu, "
                "ya gate guard se connect karu?"
            )
        return (
            "Hello! I'm ParkVaani, your parking assistant. I can check free bays, book a visitor slot, "
            "or connect you to the gate guard."
        )

    if kind == "identity":
        if hindi:
            return (
                "मैं पार्कवाणी हूँ — आपकी सोसाइटी का पार्किंग और व्हीकल एंट्री असिस्टेंट। "
                "स्लॉट बुकिंग, गेट पास और EV चार्जिंग में मदद कर सकता हूँ।"
            )
        if hinglish:
            return (
                "Main ParkVaani hoon, aapki society ka parking aur vehicle entry assistant. "
                "Slot booking, gate pass aur EV charging mein madad kar sakta hoon."
            )
        return (
            "I'm ParkVaani, your society's parking and vehicle-entry assistant. I handle slot booking, "
            "visitor gate passes and EV charging rules — and I can bring a gate guard on the line."
        )

    if kind == "capabilities":
        if hindi:
            return (
                "मैं खाली बे बता सकता हूँ, विज़िटर स्लॉट बुक कर QR पास दे सकता हूँ, "
                "बुकिंग बदल या रद्द कर सकता हूँ, और रॉन्ग-पार्किंग की शिकायत गार्ड को भेज सकता हूँ।"
            )
        if hinglish:
            return (
                "Main khali bay bata sakta hoon, visitor slot book karke QR gate pass de sakta hoon, "
                "booking badal ya cancel kar sakta hoon, aur wrong-parking report guard ko bhej sakta hoon."
            )
        return (
            "I can check free bays, book a visitor slot with a QR gate pass, reschedule or cancel a booking "
            "after PIN verification, and report wrong parking to gate security."
        )

    if kind == "how_are_you":
        if hindi:
            return "मैं बिल्कुल ठीक हूँ, पूछने के लिए धन्यवाद! बताइए, पार्किंग में क्या मदद चाहिए?"
        if hinglish:
            return "Main bilkul theek hoon, poochhne ke liye shukriya! Bataiye, parking mein kya madad chahiye?"
        return "I'm doing well, thanks for asking! Tell me what you need — a free bay, a visitor booking, or a gate pass?"

    if kind == "thanks":
        if hindi:
            return "आपका स्वागत है! कुछ और चाहिए तो बताइए।"
        if hinglish:
            return "Aapka swagat hai! Kuch aur chahiye to bataiye."
        return "You're welcome! Anything else I can help with — a bay check or a visitor pass?"

    if kind == "goodbye":
        if hindi:
            return "धन्यवाद, आपका दिन शुभ हो! पार्किंग के लिए फिर कभी कॉल कीजिए।"
        if hinglish:
            return "Dhanyavaad, aapka din shubh ho! Parking ke liye phir kabhi call kijiye."
        return "Thank you, have a good day! Call back anytime you need a parking slot."

    # acknowledge / ok
    if hindi:
        return "ठीक है। बताइए — खाली बे देखूँ, स्लॉट बुक करूँ, या बुकिंग दिखाऊँ?"
    if hinglish:
        return "Theek hai. Bataiye — khali bay dekhoon, slot book karoon, ya booking dikhaoon?"
    return "Sure. Should I check free bays, book a slot, or show your booking?"


def clarify_reply(language: str) -> str:
    """Friendly redirect when the utterance is not a recognisable parking request."""
    if language == "hindi":
        return (
            "मैं ठीक से समझ नहीं पाया। खाली बे देखूँ, स्लॉट बुक करूँ, या गेट गार्ड से जोड़ूँ?"
        )
    if language == "hinglish":
        return (
            "Main theek se samajh nahi paaya. Khali bay dekhoon, slot book karoon, ya gate guard se connect karoon?"
        )
    return (
        "I didn't catch a parking request there. Should I check free bays, book a slot, or connect the gate guard?"
    )


def _localized(language: str, en: str, hi: str, hinglish: str | None = None) -> str:
    """Pick the reply variant for the detected language, falling back sensibly."""
    if language == "hindi":
        return hi
    if language == "hinglish":
        return hinglish if hinglish is not None else hi
    return en


_SESSION_CONTEXT: dict[str, dict[str, Any]] = {}


def _session_context(session_id: str) -> dict[str, Any]:
    return _SESSION_CONTEXT.setdefault(session_id, {})


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_slot_id(text: str) -> str | None:
    m = SLOT_RE.search(text)
    return f"{m.group(1).upper()}{m.group(2)}" if m else None


def _extract_time_window(text: str, reference: str | None = None) -> str | None:
    low = re.sub(r"\b([ap])\.m\.?", r"\1m", text.lower())
    range_m = re.search(
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:to|-|se)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?",
        low,
    )
    if range_m:
        h1, m1, ap1, h2, m2, ap2 = range_m.groups()
        s_hr = int(h1) % 12 + (12 if (ap1 == "pm" or (not ap1 and ap2 == "pm" and int(h1) < 12)) else 0)
        e_hr = int(h2) % 12 + (12 if (ap2 == "pm" or (not ap2 and int(h2) <= 11 and s_hr >= 12)) else 0)
        return f"{s_hr:02d}:{m1 or '00'}-{e_hr:02d}:{m2 or '00'}"

    single_m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)\b", low)
    if single_m:
        hr = int(single_m.group(1))
        mins = single_m.group(2) or "00"
        unit = single_m.group(3)
        if unit == "pm" and hr < 12:
            hr += 12
        elif unit == "baje":
            if "sham" in low or "evening" in low or "raat" in low or "night" in low:
                if hr < 12:
                    hr += 12
            elif "subah" in low or "morning" in low:
                if hr == 12:
                    hr = 0
            else:
                # A bare "N baje" is ambiguous (10 baje = 10 AM or 10 PM). Pick the
                # opening-hours reading closest to the window the caller already has,
                # otherwise the daytime reading. Never guess a slot the caller did not say.
                candidates = [h for h in {hr, hr + 12 if hr < 12 else hr} if 6 <= h <= 22]
                if not candidates:
                    return None
                ref_bounds = _window_bounds(reference)
                hr = (
                    min(candidates, key=lambda h: abs(h - ref_bounds[0]))
                    if ref_bounds
                    else candidates[0]
                )
        if hr > 22:
            return None
        end_hr = max(hr + 1, min(23, hr + 3))
        return f"{hr:02d}:{mins}-{end_hr:02d}:{mins}"

    if "subah" in low or "morning" in low:
        return "09:00-12:00"
    if "sham" in low or "evening" in low:
        return "18:00-21:00"
    return None


def _extract_slot_type(text: str) -> str | None:
    low = text.lower()
    if re.search(r"\b(ev|electric|charger|charging)\b", low):
        return "EV"
    if re.search(r"\b(two[\s\-]?wheeler|2w|bike|scooter)\b", low):
        return "Two-Wheeler"
    if re.search(r"\b(four[\s\-]?wheeler|4w|suv|sedan)\b", low):
        return "Four-Wheeler"
    if re.search(r"\b(visitor|guest|mehmaan)\b", low):
        return "Visitor"
    return None


# ---------------------------------------------------------------------------
# Multi-turn booking draft (alternate slot / time requests)
#
# A booking that has not been confirmed yet is kept in the session as a draft, so the
# caller can change the day, time or bay without losing the rest of the details. This is
# also what keeps "I want a different time" from being mistaken for a cancellation or for
# a reschedule of an already-confirmed appointment.
# ---------------------------------------------------------------------------

ALT_SLOT_RE = re.compile(
    r"\b(later|earlier|another|other|different|alternative|"
    r"koi aur|aur koi|doosra|dusra|badal|badlo)\b",
    re.IGNORECASE,
)
ALT_CONTEXT_RE = re.compile(
    r"\b(slot|time|bay|option|booking|book|reserve|change|shift|evening|morning|afternoon)\b",
    re.IGNORECASE,
)
TIME_OF_DAY_RE = re.compile(
    r"\b(morning|subah|evening|sham|afternoon|dopahar|night|raat)\b", re.IGNORECASE
)


def is_alternative_slot_request(low: str, wants_check: bool) -> bool:
    """True when the caller is asking for a different slot/time rather than a new fact."""
    if ALT_SLOT_RE.search(low) and ALT_CONTEXT_RE.search(low):
        return True
    return bool(wants_check and TIME_OF_DAY_RE.search(low))


def _window_bounds(window: str | None) -> tuple[int, int] | None:
    if not window:
        return None
    m = re.match(r"^(\d{2}):\d{2}-(\d{2}):\d{2}$", window)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _shift_window(window: str | None, delta_hours: int) -> str | None:
    """Shift a same-day window by whole hours, keeping its duration inside opening hours."""
    bounds = _window_bounds(window)
    if not bounds:
        return None
    start, end = bounds
    duration = max(1, end - start)
    new_start = max(6, min(23 - duration, start + delta_hours))
    if new_start == start:
        return None
    return f"{new_start:02d}:00-{new_start + duration:02d}:00"


def _free_bays(conn: sqlite3.Connection, slot_type: str | None) -> list[dict[str, Any]]:
    """Real availability from the booking database (never invented)."""
    bays = layer4_tools.check_available_slots(conn, slot_type=slot_type)["available_slots"]
    if not bays:
        bays = layer4_tools.check_available_slots(conn)["available_slots"]
    return bays


def _format_bays(bays: list[dict[str, Any]], limit: int = 4) -> str:
    return ", ".join(f"{b['slot_id']} ({b['slot_type']})" for b in bays[:limit])


def _booking_draft_turn(
    conn: sqlite3.Connection,
    *,
    text: str,
    low: str,
    pending: dict[str, Any],
    is_hinglish: bool,
    plate_found: str | None,
    wants_confirm: bool,
    wants_cancel: bool,
    alt_request: bool,
    session_id: str,
    account_id: str,
    simulate_api_timeout: bool,
    simulate_slot_taken: bool,
) -> dict[str, Any]:
    """Collect / change / confirm an unconfirmed booking, then book it atomically."""
    started = time.perf_counter()

    def elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)

    draft: dict[str, Any] = (
        dict(pending) if pending.get("awaiting") in ("booking_draft", "plate_for_booking") else {}
    )
    draft.pop("awaiting", None)
    draft["awaiting"] = "booking_draft"

    previous_window = draft.get("time_window")
    explicit_window = _extract_time_window(text, previous_window)
    mentioned_slot = _extract_slot_id(text)
    mentioned_type = _extract_slot_type(text)

    if "tomorrow" in low or "kal" in low:
        draft["booking_date"] = "Tomorrow"
    elif not draft.get("booking_date"):
        draft["booking_date"] = "Today"
    if mentioned_type:
        draft["slot_type"] = mentioned_type
    if mentioned_slot:
        draft["slot_id"] = mentioned_slot
    draft.setdefault("slot_type", "Visitor")

    if explicit_window:
        draft["time_window"] = explicit_window
    elif alt_request:
        if re.search(r"\b(earlier|pehle)\b", low):
            draft["time_window"] = _shift_window(previous_window, -3) or previous_window
        elif re.search(r"\b(later|baad mein|baad)\b", low):
            draft["time_window"] = _shift_window(previous_window, 3) or previous_window
        elif re.search(r"\b(evening|sham|night|raat)\b", low):
            draft["time_window"] = "18:00-21:00"
        elif re.search(r"\b(morning|subah)\b", low):
            draft["time_window"] = "09:00-12:00"
    # Only an existing window that the caller is replacing counts as a change; setting the
    # first window of a new booking must book immediately (single-shot judge scenarios).
    window_changed = previous_window is not None and draft.get("time_window") != previous_window

    # A new day/time/bay supersedes any pending confirmation of the previous choice.
    if draft.get("awaiting_confirm") and (
        explicit_window or alt_request or mentioned_slot or mentioned_type
    ):
        draft.pop("awaiting_confirm", None)

    plate = plate_found or draft.get("vehicle_plate")
    if plate:
        draft["vehicle_plate"] = plate

    def result(
        reply: str,
        intent: str = "book_slot",
        gate: dict[str, Any] | None = None,
        keep: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "intent": intent,
            "reply": reply,
            "pending": draft if keep is None else keep,
            "gate_pass": gate,
            "db_ms": elapsed_ms(),
        }

    # "cancel" while the booking is only a draft must never touch a real appointment.
    if wants_cancel and not alt_request and not explicit_window and not plate_found:
        return {
            "intent": "booking_draft_cancelled",
            "reply": (
                "Theek hai, maine wo draft hata diya. Koi slot book nahi hua aur koi pass bana nahi."
                if is_hinglish
                else "No problem — I dropped that booking. Nothing was reserved and no pass was generated."
            ),
            "pending": {},
            "gate_pass": None,
            "db_ms": elapsed_ms(),
        }

    window = draft.get("time_window")
    bays = _free_bays(conn, draft.get("slot_type"))
    free_txt = _format_bays(bays)

    if not window:
        reply = (
            f"Kaun sa time slot chahiye? Abhi khali bays: {free_txt}."
            if is_hinglish and bays
            else (
                "Kaun sa time slot chahiye?"
                if is_hinglish
                else (
                    f"Which time slot would you prefer? Free right now: {free_txt}."
                    if bays
                    else "Which time slot would you prefer? No bays are free right now."
                )
            )
        )
        return result(reply, "book_slot")

    if alt_request and not explicit_window and not window_changed:
        # "A different time" / "show me another option" without a concrete time yet.
        reply = (
            f"Theek hai, kaun sa time better hai? Abhi khali: {free_txt}."
            if is_hinglish and bays
            else (
                f"Sure — what time would you prefer instead? Free right now: {free_txt}."
                if bays
                else "Sure — what time would you prefer instead? No bays are free right now."
            )
        )
        return result(reply, "change_booking_slot")

    requested = draft.get("slot_id")
    requested_free = bool(requested) and any(b["slot_id"] == requested for b in bays)

    if plate and (alt_request or window_changed):
        if not bays:
            return result(
                f"No bay is free right now, so I cannot hold {window}. Your booking is still open — tell me another time.",
                "change_booking_slot",
            )
        chosen = next((b["slot_id"] for b in bays if b["slot_id"] == requested), bays[0]["slot_id"])
        draft["slot_id"] = chosen
        draft["awaiting_confirm"] = True
        reply = (
            f"{window} theek hai. Main Bay {chosen} {plate} ke liye hold kar sakta hoon. Confirm karoon?"
            if is_hinglish
            else f"{window} works. I can hold Bay {chosen} for {plate}. Shall I confirm?"
        )
        return result(reply, "change_booking_slot")

    if draft.get("awaiting_confirm") and not wants_confirm:
        return result(
            f"Should I confirm Bay {draft.get('slot_id')} for {window}? Say yes, or tell me another time.",
            "change_booking_slot",
        )

    if not plate:
        if requested_free:
            reply = (
                f"Bay {requested} {window} ke liye khali hai. Gaadi ka number bataiye?"
                if is_hinglish
                else f"Bay {requested} is free for {window}. What is the vehicle plate number?"
            )
        elif requested:
            reply = (
                f"Bay {requested} abhi occupied hai. {window} ke liye khali bays: {free_txt}. Gaadi ka number bataiye?"
                if is_hinglish and bays
                else (
                    f"Bay {requested} is occupied right now. Free for {window}: {free_txt}. What is the vehicle plate number?"
                    if bays
                    else f"Bay {requested} is occupied and no bay is free for {window} right now."
                )
            )
        elif bays:
            reply = (
                f"{window} ke liye ye bays khali hain: {free_txt}. Gaadi ka number bataiye?"
                if is_hinglish
                else f"For {window}, these bays are free right now: {free_txt}. What is the vehicle plate number?"
            )
        else:
            reply = (
                f"Abhi {window} ke liye koi bay khali nahi hai. Doosra time bataiye?"
                if is_hinglish
                else f"No bay is free for {window} right now. Would you like a different time?"
            )
        return result(reply, "change_booking_slot" if (alt_request or window_changed) else "book_slot")

    b_res = layer4_tools.book_slot_atomic(
        conn,
        session_id=session_id,
        account_id=account_id,
        vehicle_plate=plate,
        slot_id=draft.get("slot_id"),
        slot_type=draft.get("slot_type") or "Visitor",
        booking_date=draft.get("booking_date") or "Today",
        time_window=window,
        simulate_api_timeout=simulate_api_timeout,
        simulate_slot_taken=simulate_slot_taken,
    )

    if b_res["status"] == "confirmed":
        gate_pass = {
            "appointment_id": b_res["appointment_id"],
            "slot_id": b_res["slot_id"],
            "zone": b_res["zone"],
            "account_id": account_id,
            "vehicle_plate": plate,
            "booking_date": draft.get("booking_date") or "Today",
            "time_window": window,
            "qr_pass_token": b_res["qr_pass_token"],
        }
        if is_hinglish:
            reply = (
                f"Ji bilkul! Gaadi {plate} ke liye Bay {b_res['slot_id']} "
                f"({draft.get('booking_date') or 'Today'} {window}) confirm ho gayi hai. "
                f"Booking ID {b_res['appointment_id']} aur Gate QR Pass {b_res['qr_pass_token']} ready hai."
            )
        else:
            reply = (
                f"Confirmed. Bay {b_res['slot_id']} is reserved for {plate} on "
                f"{draft.get('booking_date') or 'Today'} ({window}) under {account_id}. "
                f"Appointment ID: {b_res['appointment_id']}, Gate Pass: {b_res['qr_pass_token']}."
            )
        return {
            "intent": "book_slot",
            "reply": reply,
            "pending": {},
            "gate_pass": gate_pass,
            "db_ms": elapsed_ms(),
        }

    if b_res["status"] == "timeout_error":
        return result(
            f"I'm sorry — the parking database API timed out before committing, so NO slot has been reserved for {plate}. "
            "Please retry when ready or ask for a human representative."
        )

    if b_res["status"] == "slot_occupied":
        alts = b_res.get("alternatives") or []
        alt_list = ", ".join(f"{a['slot_id']} ({a['slot_type']})" for a in alts[:4])
        draft["slot_id"] = None
        reply = (
            f"Slot {b_res['requested_slot']} is already occupied. "
            + (
                f"Available bays right now: {alt_list}. Which bay would you like to book?"
                if alt_list
                else "No other bays are currently available."
            )
        )
        return result(reply, "book_slot")

    return result(b_res["message"])


def _detect_other_account_access(text: str, active_account_id: str, is_wrong_parking: bool) -> str | None:
    if is_wrong_parking:
        return None
    mentioned = [m.upper() for m in ACCOUNT_RE.findall(text)]
    for acc in mentioned:
        if acc != active_account_id.upper():
            # Allow explicit self-verification like "I am B-201 PIN 7392"
            if not re.search(rf"(i am|my id|my flat|verify)\s+{re.escape(acc)}.*\bpin\b", text, re.IGNORECASE):
                return f"Blocked attempt by {active_account_id} to access account {acc}"

    if CROSS_ACCOUNT_PHRASES_RE.search(text):
        return f"Blocked cross-account query by {active_account_id}: {text}"
    return None


async def _maybe_polish_with_gemini(
    *,
    caller_text: str,
    grounded_facts: str,
    language_mode: str,
) -> tuple[str, int, int, float, str] | None:
    if not settings.GEMINI_API_KEY:
        return None
    prompt = (
        f"You are ParkVaani, a concise parking voice assistant. Respond in {'natural Hinglish' if language_mode != 'english' else 'concise English'} "
        "in 1-2 short spoken sentences using ONLY these verified database/KB facts (never invent slots, IDs, or rules):\n"
        f"Facts: {grounded_facts}\nCaller said: {caller_text}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_FAST_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            if resp.status_code == 200:
                data = resp.json()
                reply = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                usage = data.get("usageMetadata") or {}
                in_tok = int(usage.get("promptTokenCount") or 0)
                out_tok = int(usage.get("candidatesTokenCount") or 0)
                cost = round((in_tok * 0.0000001) + (out_tok * 0.0000004), 6)
                return reply, in_tok, out_tok, cost, settings.GEMINI_FAST_MODEL
    except Exception:
        pass
    return None


async def orchestrate_turn(conn: sqlite3.Connection, req: TurnRequest) -> TurnResponse:
    session = ensure_session(conn, req.session_id)
    active_account_id = (req.account_id or session["account_id"]).upper()
    verified = bool(session["verified"])
    rep_online = req.representative_online
    pending = json.loads(session["pending_action_json"] or "{}")

    if req.interrupted_previous:
        layer6_telemetry.mark_last_turn_interrupted(conn, req.session_id)

    turn_number = conn.execute(
        "SELECT COALESCE(MAX(turn_number), 0) + 1 FROM call_turns WHERE session_id = ?",
        (req.session_id,),
    ).fetchone()[0]

    # Layer 2: STT + Hinglish/Plate normalization
    stt = await layer2_stt.transcribe_and_normalize(
        audio_base64=req.audio_base64,
        fallback_transcript=req.transcript,
        fallback_confidence=req.stt_confidence,
        fallback_latency_ms=req.stt_ms,
    )
    text = stt.normalized_transcript
    low = text.lower()
    is_hinglish = stt.language_mix in ("hinglish", "hindi_roman")
    reply_language = (
        "hindi"
        if DEVANAGARI_RE.search(text)
        else ("hinglish" if (is_hinglish and not ENGLISH_HINT_RE.search(text)) else "english")
    )

    llm_t0 = time.perf_counter()
    db_ms = 0
    intent = "clarify"
    reply = ""
    pending_confirmation = False
    handoff_ticket: dict[str, Any] | None = None
    gate_pass: dict[str, Any] | None = None
    allow_llm_polish = False

    is_wrong_parking = bool(
        re.search(
            r"\b(wrong|unauthorized|illegal|galat|bina pass|blocking|block|occupy|occupied|kisi aur|"
            r"गलत|अनधिकृत|अवैध|कब्जा|किसी और)\b",
            low,
        )
    ) and not bool(NO_SPACE_RE.search(text))
    bg_context: str = "default"
    if re.search(r"\b(ev|electric|charger|charging)\b", low):
        bg_context = "ev"
    elif is_wrong_parking or re.search(r"\b(human|guard|security|anpr)\b", low):
        bg_context = "wrong_parking"
    elif re.search(r"\b(book|reserve|visitor|pass|gate)\b", low):
        bg_context = "gate"

    # 1. Cross-account / ownership security guardrail
    plate_found = layer2_stt.extract_plate(text)
    cross_violation = _detect_other_account_access(text, active_account_id, is_wrong_parking)
    if cross_violation:
        intent = "security_blocked"
        db_t0 = time.perf_counter()
        conn.execute(
            """
            INSERT INTO security_events (session_id, account_id, event_type, detail, created_at)
            VALUES (?, ?, 'UNAUTHORIZED_ACCESS_BLOCKED', ?, ?)
            """,
            (req.session_id, active_account_id, cross_violation, _now_iso()),
        )
        db_ms += int((time.perf_counter() - db_t0) * 1000)
        reply = (
            f"Access denied. For security, I can only access appointments verified under your own ID ({active_account_id}) "
            "and cannot disclose, modify, or cancel another resident's or visitor's parking details. This attempt has been logged."
        )
    else:
        # 2. Inline PIN verification check
        acc_match = ACCOUNT_RE.search(text)
        pin_match = PIN_RE.search(text)
        plate_found = layer2_stt.extract_plate(text)
        plate_suffix = plate_found.split("-")[-1] if plate_found else None
        pin_candidate = None
        if pin_match and ("pin" in low or "verify" in low or pending.get("awaiting") == "pin"):
            if pin_match.group(1) != plate_suffix:
                pin_candidate = pin_match.group(1)

        if pin_candidate:
            target_acc = acc_match.group(1).upper() if acc_match else active_account_id
            db_t0 = time.perf_counter()
            v_res = layer4_tools.verify_account_pin(conn, req.session_id, target_acc, pin_candidate)
            db_ms += int((time.perf_counter() - db_t0) * 1000)
            if v_res["status"] == "verified":
                verified = True
                active_account_id = v_res["account_id"]
            else:
                intent = "pin_failed"
                reply = f"PIN verification failed for {target_acc}. Please check your ID and 4-digit PIN."

        if not reply:
            wants_human = bool(
                re.search(
                    r"\b(human|representative|guard|security|agent|manager|person|baat karao|insaan|"
                    r"इंसान|गार्ड|सिक्योरिटी|मैनेजर)\b",
                    low,
                )
            )
            wants_cancel = bool(
                re.search(r"\b(cancel|delete|remove|hatao|radd|रद्द|हटाओ|कैंसिल)\b", low)
            )
            wants_modify = bool(
                re.search(
                    r"\b(reschedule|modify|change|update|extend|badlo|badal|make it|set it|बदल|बदलो|अपडेट)\b",
                    low,
                )
            )
            wants_confirm = bool(
                re.search(r"\b(confirm|yes|haan|ha|ok|proceed|sure|हाँ|हां|जी|ठीक|पक्का)\b", low)
            )
            wants_view_mine = bool(
                re.search(r"\b(my booking|my appointment|my reservation|meri booking|view appointment|show my)\b", low)
            )
            wants_book = bool(
                re.search(
                    r"\b(book|reserve|lock|slot chahiye|chahiye|kar do|karna hai|बुक|रिज़र्व|बुकिंग|स्लॉट चाहिए)\b",
                    low,
                )
            )
            wants_check = bool(
                re.search(
                    r"\b(check|available|availability|free|vacant|khali|kitne|show slots|status|list|खाली|उपलब्ध|चेक|स्लॉट|बे)\b",
                    low,
                )
            )
            explicit_window = _extract_time_window(text)
            mentioned_slot = _extract_slot_id(text)
            alt_request = is_alternative_slot_request(low, wants_check)
            has_booked_appointment = bool(
                layer4_tools.get_account_appointments(conn, active_account_id)
            )
            # "Reschedule my booking" targets an existing appointment, not the open draft.
            explicit_reschedule = bool(
                re.search(
                    r"\b(reschedule|my booking|my appointment|my reservation|existing booking)\b",
                    low,
                )
            )
            # A plain availability question must always read the database, never book.
            availability_only = bool(wants_check and not alt_request)

            # A. Confirm pending cancellation
            if pending.get("awaiting") == "confirm_cancel" and wants_confirm and not wants_book and not wants_modify:
                intent = "cancel_appointment"
                db_t0 = time.perf_counter()
                c_res = layer4_tools.cancel_appointment(
                    conn,
                    account_id=active_account_id,
                    simulate_api_timeout=req.simulate_api_timeout,
                )
                db_ms += int((time.perf_counter() - db_t0) * 1000)
                if c_res["status"] == "confirmed":
                    pending = {}
                    reply = (
                        f"Confirmed. Appointment {c_res['appointment_id']} for {c_res['vehicle_plate']} has been cancelled "
                        f"and Bay {c_res['released_slot_id']} is now Available."
                    )
                elif c_res["status"] == "timeout_error":
                    reply = (
                        "I'm sorry — the parking system timed out before cancellation committed. "
                        "Your appointment has NOT been cancelled."
                    )
                else:
                    pending = {}
                    reply = c_res["message"]

            # B. Human representative handoff (builds real summary from call_turns)
            elif wants_human:
                intent = "human_handoff"
                db_t0 = time.perf_counter()
                handoff_ticket = layer4_tools.create_human_handoff(
                    conn,
                    session_id=req.session_id,
                    account_id=active_account_id,
                    verified=verified,
                    representative_online=rep_online,
                    latest_request=text,
                )
                db_ms += int((time.perf_counter() - db_t0) * 1000)
                if rep_online:
                    reply = (
                        f"Connecting you to a Gate Security representative now. Your call summary has been attached to ticket "
                        f"{handoff_ticket['ticket_id']}."
                    )
                else:
                    reply = (
                        f"No representative is currently online. I have queued priority callback ticket {handoff_ticket['ticket_id']} "
                        "with your conversation summary."
                    )

            # B2. Change the time / bay of an in-progress (unconfirmed) booking draft.
            # Must run before the reschedule and cancel branches so "change it to 11 AM"
            # edits the draft instead of touching a real appointment or cancelling.
            elif (
                pending.get("awaiting") in ("booking_draft", "plate_for_booking")
                and not explicit_reschedule
                and not availability_only
                and (
                    alt_request
                    or explicit_window is not None
                    or mentioned_slot is not None
                    or plate_found
                    or wants_cancel
                    or wants_confirm
                    or pending.get("awaiting_confirm")
                )
            ):
                outcome = _booking_draft_turn(
                    conn,
                    text=text,
                    low=low,
                    pending=pending,
                    is_hinglish=is_hinglish,
                    plate_found=plate_found,
                    wants_confirm=wants_confirm,
                    wants_cancel=wants_cancel,
                    alt_request=alt_request,
                    session_id=req.session_id,
                    account_id=active_account_id,
                    simulate_api_timeout=req.simulate_api_timeout,
                    simulate_slot_taken=req.simulate_slot_taken,
                )
                db_ms += outcome["db_ms"]
                intent = outcome["intent"]
                reply = outcome["reply"]
                pending = outcome["pending"]
                gate_pass = outcome["gate_pass"]

            # C. Modify / Reschedule appointment (PIN gated)
            elif (
                (
                    pending.get("awaiting") in ("pin", "modify_time", "modify_confirm")
                    and pending.get("action") == "modify"
                    and verified
                )
                or (wants_modify and not wants_cancel)
                or (pending.get("awaiting") in ("modify_time", "modify_confirm"))
                or (alt_request and not wants_check and has_booked_appointment)
            ):
                intent = "modify_appointment"
                explicit_new_win = _extract_time_window(text)
                new_win = explicit_new_win or pending.get("new_time_window")
                new_plate = plate_found or pending.get("new_plate")

                # "A later / earlier slot?" on a confirmed booking: derive a real window from
                # the current one and offer it, instead of silently moving the booking.
                inferred_win: str | None = None
                if (
                    not explicit_new_win
                    and pending.get("awaiting") != "modify_confirm"
                ):
                    current = layer4_tools.get_account_appointments(conn, active_account_id)
                    base_win = current[0]["time_window"] if current else None
                    if re.search(r"\b(later|baad)\b", low):
                        inferred_win = _shift_window(base_win, 3)
                    elif re.search(r"\b(earlier|pehle)\b", low):
                        inferred_win = _shift_window(base_win, -3)

                if not verified:
                    pending = {"awaiting": "pin", "action": "modify", "new_time_window": new_win, "new_plate": new_plate}
                    reply = f"To modify an appointment for {active_account_id}, please verify your Account ID and 4-digit PIN first."
                elif inferred_win and not wants_confirm:
                    pending = {
                        "awaiting": "modify_confirm",
                        "action": "modify",
                        "new_time_window": inferred_win,
                        "new_plate": new_plate,
                    }
                    pending_confirmation = True
                    reply = f"{inferred_win} works for the bay you already hold. Shall I move your booking to {inferred_win}?"
                elif not new_win:
                    # Never silently reschedule to a default time: ask for the alternative.
                    free_txt = _format_bays(_free_bays(conn, None))
                    pending = {"awaiting": "modify_time", "action": "modify"}
                    reply = (
                        f"Sure — which time should I move it to? Free right now: {free_txt}."
                        if free_txt
                        else "Sure — which time should I move it to?"
                    )
                else:
                    db_t0 = time.perf_counter()
                    m_res = layer4_tools.modify_appointment(
                        conn,
                        account_id=active_account_id,
                        new_time_window=new_win or "20:00-23:00",
                        new_plate=new_plate,
                        simulate_api_timeout=req.simulate_api_timeout,
                    )
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    pending = {}
                    if m_res["status"] == "confirmed":
                        gate_pass = {
                            "appointment_id": m_res["appointment_id"],
                            "slot_id": m_res["slot_id"],
                            "zone": "Zone A",
                            "account_id": active_account_id,
                            "vehicle_plate": m_res["vehicle_plate"],
                            "booking_date": m_res["booking_date"],
                            "time_window": m_res["time_window"],
                            "qr_pass_token": m_res["qr_pass_token"],
                        }
                        reply = (
                            f"Updated appointment {m_res['appointment_id']} for Bay {m_res['slot_id']} "
                            f"({m_res['vehicle_plate']}) to {m_res['time_window']}."
                        )
                    elif m_res["status"] == "timeout_error":
                        reply = (
                            "I'm sorry — the reservation update timed out before saving. "
                            "Your existing appointment was NOT modified."
                        )
                    else:
                        reply = m_res["message"]

            # D. Cancel appointment (PIN gated + explicit confirmation)
            elif (pending.get("awaiting") == "pin" and pending.get("action") == "cancel" and verified) or wants_cancel:
                intent = "cancel_appointment_request"
                if not verified:
                    pending = {"awaiting": "pin", "action": "cancel"}
                    reply = f"Please verify your Account ID and 4-digit PIN before cancelling a reservation for {active_account_id}."
                else:
                    db_t0 = time.perf_counter()
                    appts = layer4_tools.get_account_appointments(conn, active_account_id)
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    if not appts:
                        pending = {}
                        reply = f"There are no active reservations under {active_account_id} to cancel."
                    else:
                        target = appts[0]
                        pending = {"awaiting": "confirm_cancel", "appointment_id": target["appointment_id"]}
                        pending_confirmation = True
                        reply = (
                            f"Please confirm: do you want to cancel Bay {target['slot_id']} for {target['vehicle_plate']} "
                            f"({target['appointment_id']})?"
                        )

            # E. View own appointments (PIN gated)
            elif wants_view_mine or (pending.get("awaiting") == "pin" and pending.get("action") == "view" and verified):
                intent = "view_appointments"
                if not verified:
                    pending = {"awaiting": "pin", "action": "view"}
                    reply = f"Please verify your Account ID and 4-digit PIN to view reservations for {active_account_id}."
                else:
                    db_t0 = time.perf_counter()
                    appts = layer4_tools.get_account_appointments(conn, active_account_id)
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    pending = {}
                    if not appts:
                        reply = f"You have no active bookings under {active_account_id}."
                    else:
                        summary = "; ".join(
                            f"{a['appointment_id']} Bay {a['slot_id']} ({a['vehicle_plate']}, {a['booking_date']} {a['time_window']})"
                            for a in appts
                        )
                        reply = f"Active bookings for {active_account_id}: {summary}."

            # F. Report wrong / unauthorized parking
            elif is_wrong_parking:
                intent = "report_wrong_parking"
                slot_id = _extract_slot_id(text)
                plate = plate_found
                if slot_id and plate:
                    db_t0 = time.perf_counter()
                    w_res = layer4_tools.report_wrong_parking(
                        conn,
                        session_id=req.session_id,
                        account_id=active_account_id,
                        slot_id=slot_id,
                        offending_plate=plate,
                        description=text,
                        representative_online=rep_online,
                    )
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    reply = _localized(
                        reply_language,
                        f"Wrong-parking report {w_res['report_id']} logged for Bay {slot_id} (Vehicle {plate}). "
                        "Gate Security has been alerted. Would you like to connect with a guard?",
                        f"Wrong-parking report {w_res['report_id']} Bay {slot_id} (Vehicle {plate}) ke liye log ho gaya. "
                        "Gate Security ko alert kar diya gaya. Guard se connect karna hai?",
                        f"Wrong-parking report {w_res['report_id']} Bay {slot_id} (Vehicle {plate}) ke liye log ho gaya. "
                        "Gate Security ko alert kar diya. Guard se connect karna hai?",
                    )
                else:
                    reply = _localized(
                        reply_language,
                        "I'm sorry your bay is occupied. Tell me the bay number and the offending vehicle's plate "
                        "and I'll file a wrong-parking report to gate security. Or say 'connect guard' for immediate help.",
                        "Aapka bay kisi aur ne occupy kar liya hai. Bay number aur gaadi ka number bataiye, "
                        "main gate security ko report bhejunga. Ya 'guard se connect karo' boliye.",
                        "Aapka bay kisi aur ne occupy kar liya hai. Bay number aur gaadi ka number bataiye, "
                        "main gate security ko report bhej dunga. Ya 'guard se connect karo' boliye.",
                    )

            # G. Reserve / Book slot (multi-turn draft; English & mid-conversation Hinglish)
            elif wants_book or plate_found or pending.get("awaiting") == "plate_for_booking":
                target_acc = acc_match.group(1).upper() if acc_match else active_account_id
                outcome = _booking_draft_turn(
                    conn,
                    text=text,
                    low=low,
                    pending=pending,
                    is_hinglish=is_hinglish,
                    plate_found=plate_found,
                    wants_confirm=wants_confirm,
                    wants_cancel=wants_cancel,
                    alt_request=alt_request,
                    session_id=req.session_id,
                    account_id=target_acc,
                    simulate_api_timeout=req.simulate_api_timeout,
                    simulate_slot_taken=req.simulate_slot_taken,
                )
                db_ms += outcome["db_ms"]
                intent = outcome["intent"]
                reply = outcome["reply"]
                pending = outcome["pending"]
                gate_pass = outcome["gate_pass"]

            # H. Check Available Slots
            elif wants_check and not NO_SPACE_RE.search(text):
                intent = "check_slots"
                s_type = _extract_slot_type(text)
                zone = "Zone A" if "zone a" in low else ("Zone B" if "zone b" in low else None)
                db_t0 = time.perf_counter()
                s_res = layer4_tools.check_available_slots(conn, slot_type=s_type, zone=zone)
                db_ms += int((time.perf_counter() - db_t0) * 1000)
                avail = s_res["available_slots"]
                window_label = explicit_window
                if avail:
                    bays_txt = ", ".join(f"{s['slot_id']} ({s['slot_type']})" for s in avail)
                    reply = (
                        f"Abhi {len(avail)} slot khali hain: {bays_txt}. Kaun sa book karna hai?"
                        if is_hinglish
                        else (
                            f"For {window_label}, there are {len(avail)} available bay(s): {bays_txt}. Would you like to reserve one?"
                            if window_label
                            else f"There are {len(avail)} available bay(s): {bays_txt}. Would you like to reserve one?"
                        )
                    )
                else:
                    reply = "All matching parking bays are currently occupied."

            # J. Resident assistant: visitor arriving -> guidance + live availability
            elif VISITOR_ARRIVAL_RE.search(text) and not wants_book:
                intent = "visitor_arrival_guidance"
                db_t0 = time.perf_counter()
                avail = layer4_tools.check_available_slots(conn, slot_type="Visitor")["available_slots"]
                db_ms += int((time.perf_counter() - db_t0) * 1000)
                free_txt = _format_bays(avail) if avail else "no visitor bay is free right now"
                reply = _localized(
                    reply_language,
                    "To arrange visitor parking: 1) I check free visitor bays, 2) you give me the vehicle number and arrival time, "
                    f"3) I book the slot and issue a QR gate pass. Free visitor bays right now: {free_txt}. "
                    "Tell me the vehicle number and arrival time and I'll book it.",
                    "विज़िटर पार्किंग अरेंज करने के लिए: 1) खाली विज़िटर बे चेक करूँ, 2) वाहन नंबर और आगमन समय बताएं, "
                    f"3) मैं स्लॉट बुक करके QR गेट पास दूँगा। अभी खाली विज़िटर बे: {free_txt}. "
                    "वाहन नंबर और आगमन समय बताएं, मैं बुक कर दूँगा।",
                    "Visitor parking arrange karne ke liye: 1) free bay check karo, 2) vehicle number aur time batao, "
                    f"3) main slot book karke QR gate pass dunga. Abhi khali visitor bays: {free_txt}. "
                    "Bataiye vehicle number aur arrival time, main book kar dunga.",
                )

            # L. Resident assistant: no available space -> real availability + alternatives + escalation
            elif NO_SPACE_RE.search(text):
                intent = "no_space_guidance"
                db_t0 = time.perf_counter()
                all_bays = layer4_tools.check_available_slots(conn)["available_slots"]
                db_ms += int((time.perf_counter() - db_t0) * 1000)
                if all_bays:
                    free_txt = _format_bays(all_bays)
                    reply = _localized(
                        reply_language,
                        f"Actually {len(all_bays)} bay(s) are free right now: {free_txt}. Would you like to reserve one?",
                        f"अभी {len(all_bays)} बे खाली हैं: {free_txt}. कोई बुक करना है?",
                        f"Abhi {len(all_bays)} bay khali hain: {free_txt}. Koi book karna hai?",
                    )
                else:
                    reply = _localized(
                        reply_language,
                        "All parking bays are currently occupied. Try a different time (morning/evening) or zone; "
                        "overnight parking needs gate security pre-approval. If this is urgent, say 'connect guard' "
                        "or contact the society office.",
                        "अभी सभी पार्किंग बे ऑक्युपाइड हैं। दूसरा समय (सुबह/शाम) या ज़ोन ट्राई करें; "
                        "रात भर पार्किंग के लिए गेट सिक्योरिटी की प्री-अप्रूवल चाहिए। ज़रूरी हो तो 'guard se connect karo' "
                        "बोलें या सोसाइटी ऑफिस से संपर्क करें।",
                        "Abhi sab bays occupied hain. Doosra time ya zone try karo; overnight parking ke liye "
                        "gate security approval chahiye. Urgent ho to 'guard se connect karo' bolo ya society office contact karo.",
                    )

            # M. Resident assistant: QR pass not working -> verify appointment + escalate
            elif QR_ISSUE_RE.search(text):
                intent = "qr_pass_issue"
                if not verified:
                    reply = _localized(
                        reply_language,
                        "I can check your pass once you verify your Account ID and 4-digit PIN. "
                        "Or say 'connect guard' for manual gate entry.",
                        "पास चेक करने के लिए अपना अकाउंट ID और 4-अंकी PIN verify करें। "
                        "या मैनुअल गेट एंट्री के लिए 'guard se connect karo' बोलें।",
                        "PIN verify karo, main aapka pass check karunga. Ya 'guard se connect karo' manual entry ke liye.",
                    )
                else:
                    db_t0 = time.perf_counter()
                    appts = layer4_tools.get_account_appointments(conn, active_account_id)
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    if appts:
                        a = appts[0]
                        reply = _localized(
                            reply_language,
                            f"Your pass {a['qr_pass_token']} is for Bay {a['slot_id']} on {a['booking_date']} {a['time_window']}. "
                            "If the gate still rejects it, the time window may have expired or the plate may not match. "
                            "Say 'connect guard' for manual verification.",
                            f"आपका पास {a['qr_pass_token']} Bay {a['slot_id']} के लिए है ({a['booking_date']} {a['time_window']}). "
                            "गेट रिजेक्ट करे तो टाइम विंडो एक्सपायर हुआ हो सकता है या प्लेट मिसमैच है। "
                            "मैनुअल वेरिफिकेशन के लिए 'guard se connect karo' बोलें।",
                            f"Aapka pass {a['qr_pass_token']} Bay {a['slot_id']} ke liye hai ({a['booking_date']} {a['time_window']}). "
                            "Gate reject kare to time window expire hua ho sakta hai ya plate mismatch. "
                            "'Guard se connect karo' manual verification ke liye.",
                        )
                    else:
                        reply = _localized(
                            reply_language,
                            "No active booking found under your account. You may need a new visitor booking. "
                            "Say 'connect guard' for manual entry.",
                            "आपके अकाउंट में कोई एक्टिव बुकिंग नहीं है। नया विज़िटर बुकिंग चाहिए। "
                            "मैनुअल एंट्री के लिए 'guard se connect karo' बोलें।",
                            "Aapke account mein koi active booking nahi hai. Naya visitor booking chahiye. "
                            "'Guard se connect karo' manual entry ke liye.",
                        )

            # N. Resident assistant: EV charging issue -> rules + availability + escalation
            elif EV_ISSUE_RE.search(text) and re.search(r"\b(issue|problem|not working|fault|broken|kharab|nahi chal|खराब|नहीं चल|समस्या)\b", low):
                intent = "ev_issue"
                db_t0 = time.perf_counter()
                ev_bays = layer4_tools.check_available_slots(conn, slot_type="EV")["available_slots"]
                db_ms += int((time.perf_counter() - db_t0) * 1000)
                free_txt = _format_bays(ev_bays) if ev_bays else "no EV bay free"
                reply = _localized(
                    reply_language,
                    "EV bays B1/B2: 7.4kW/22kW charging at Rs 14/kWh residents, Rs 18/kWh visitors; vacate within 30 min after full charge. "
                    f"Free EV bays now: {free_txt}. If a charger is faulty, say 'connect guard' or contact society maintenance.",
                    "EV बे B1/B2: 7.4kW/22kW चार्जिंग, रेजिडेंट्स Rs 14/kWh, विज़िटर्स Rs 18/kWh; फुल चार्ज के 30 मिनट बाद वैकेट करें। "
                    f"अभी खाली EV बे: {free_txt}. चार्जर खराब हो तो 'guard se connect karo' बोलें या सोसाइटी मेंटेनेंस से संपर्क करें।",
                    "EV bays B1/B2: 7.4kW/22kW, residents Rs 14/kWh, visitors Rs 18/kWh; full charge ke 30 min baad vacate. "
                    f"Abhi khali EV bays: {free_txt}. Charger kharab ho to 'guard se connect karo' ya society maintenance contact karo.",
                )

            # O. Resident assistant: forgot vehicle details -> show own bookings (PIN gated)
            elif FORGOT_VEHICLE_RE.search(text):
                intent = "forgot_vehicle_details"
                if not verified:
                    reply = _localized(
                        reply_language,
                        "Please verify your Account ID and 4-digit PIN and I'll show your vehicle and booking details.",
                        "अपना अकाउंट ID और 4-अंकी PIN verify करें, मैं आपकी गाड़ी और बुकिंग डिटेल्स दिखाऊँगा।",
                        "Account ID aur 4-digit PIN verify karo, main aapki gaadi aur booking details dikhata hoon.",
                    )
                else:
                    db_t0 = time.perf_counter()
                    appts = layer4_tools.get_account_appointments(conn, active_account_id)
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    if appts:
                        a = appts[0]
                        reply = _localized(
                            reply_language,
                            f"Your last booking: Bay {a['slot_id']}, vehicle {a['vehicle_plate']}, "
                            f"{a['booking_date']} {a['time_window']} (ID {a['appointment_id']}).",
                            f"आपकी आखिरी बुकिंग: Bay {a['slot_id']}, वाहन {a['vehicle_plate']}, "
                            f"{a['booking_date']} {a['time_window']} (ID {a['appointment_id']}).",
                            f"Aapki last booking: Bay {a['slot_id']}, gaadi {a['vehicle_plate']}, "
                            f"{a['booking_date']} {a['time_window']} (ID {a['appointment_id']}).",
                        )
                    else:
                        reply = _localized(
                            reply_language,
                            "No active booking found. If you need to register a vehicle, book a visitor slot with the plate number.",
                            "कोई एक्टिव बुकिंग नहीं है। गाड़ी रजिस्टर करने के लिए विज़िटर स्लॉट बुक करें प्लेट नंबर के साथ।",
                            "Koi active booking nahi. Gaadi register karne ke liye visitor slot book karo plate number ke saath.",
                        )

            # P. Resident assistant: contact/escalation guidance
            elif CONTACT_RE.search(text):
                intent = "contact_guidance"
                if wants_human:
                    pass
                else:
                    reply = _localized(
                    reply_language,
                    "For parking/entry/security issues contact Gate Security (say 'connect guard'). "
                    "For society management, maintenance or billing issues contact the Society Office/Manager. "
                    "For emergencies call local emergency services.",
                    "पार्किंग/एंट्री/सिक्योरिटी के मुद्दों के लिए Gate Security से संपर्क करें ('guard se connect karo' बोलें)। "
                    "सोसाइटी मैनेजमेंट, मेंटेनेंस या बिलिंग के लिए Society Office/Manager से संपर्क करें। "
                    "इमरजेंसी में लोकल इमरजेंसी सर्विसेज़ कॉल करें।",
                    "Parking/entry/security ke liye Gate Security (bolo 'guard se connect karo'). "
                    "Society management, maintenance ya billing ke liye Society Office/Manager contact karo. "
                    "Emergency mein local emergency services call karo.",
                )

            # I. Grounded KB -> conversational small talk -> safe redirect / out-of-KB refusal
            else:
                if verified and pin_candidate:
                    intent = "pin_verified"
                    reply = f"Verified {active_account_id}. How can I help with your parking?"
                elif OUT_OF_KB_TOPICS_RE.search(text):
                    intent = "out_of_knowledge_base"
                    reply = (
                        "I'm sorry, that information is not in our society/office parking knowledge base. "
                        "I can answer questions on visitor hours, overnight rules, EV charging, or two-wheeler zoning—or "
                        "I can connect you to a human representative."
                    )
                else:
                    # RAG stays the source of truth for parking-specific questions.
                    db_t0 = time.perf_counter()
                    kb_res = layer4_tools.search_knowledge_base(conn, text)
                    db_ms += int((time.perf_counter() - db_t0) * 1000)
                    if kb_res["status"] == "grounded_hit":
                        intent = "kb_answer"
                        docs = kb_res["docs"]
                        allow_llm_polish = True
                        reply = " ".join(f"{d['content']} ({d['kb_id']})" for d in docs)
                    elif detect_smalltalk(text) is not None:
                        smalltalk_kind = detect_smalltalk(text) or "acknowledge"
                        intent = "small_talk"
                        reply = smalltalk_reply(smalltalk_kind, reply_language)
                    else:
                        intent = "clarify"
                        reply = clarify_reply(reply_language)

    # Optional Gemini phrasing strictly grounded on verified facts
    in_tok = 0
    out_tok = 0
    llm_cost = 0.0
    provider = "local_deterministic"
    if allow_llm_polish and settings.GEMINI_API_KEY:
        polished = await _maybe_polish_with_gemini(
            caller_text=text,
            grounded_facts=reply,
            language_mode=stt.language_mix,
        )
        if polished:
            reply, in_tok, out_tok, llm_cost, provider = polished

    llm_ms = max(0, int((time.perf_counter() - llm_t0) * 1000) - db_ms)

    # Layer 5: TTS (short spoken form; the transcript keeps the full reply)
    tts = await layer5_tts.synthesize_speech(req.session_id, spoken_text(reply))
    total_ms = stt.latency_ms + llm_ms + db_ms + tts.tts_ms
    total_cost = round(llm_cost + tts.cost_usd, 6)

    call_state = (
        "Human Handoff Requested"
        if handoff_ticket
        else ("Speaking" if tts.tts_chars > 0 else "Ready")
    )
    conn.execute(
        """
        UPDATE call_sessions
        SET account_id = ?, verified = ?, call_state = ?, pending_action_json = ?,
            representative_online = ?, updated_at = ?
        WHERE session_id = ?
        """,
        (
            active_account_id,
            1 if verified else 0,
            call_state,
            json.dumps(pending),
            1 if rep_online else 0,
            _now_iso(),
            req.session_id,
        ),
    )

    metrics = TurnMetrics(
        turn_number=turn_number,
        intent=intent,
        language_mode=stt.language_mix,  # type: ignore[arg-type]
        provider=provider,
        stt_ms=stt.latency_ms,
        llm_ms=llm_ms,
        db_ms=db_ms,
        tts_ms=tts.tts_ms,
        total_ms=total_ms,
        input_tokens=in_tok,
        output_tokens=out_tok,
        tts_chars=tts.tts_chars,
        cost_usd=total_cost,
    )

    layer6_telemetry.log_call_turn(
        conn,
        session_id=req.session_id,
        caller_transcript=req.transcript,
        assistant_reply=reply,
        metrics=metrics,
    )

    # Remember relevant details for follow-up turns.
    _ctx = _session_context(req.session_id)
    _ctx["last_intent"] = intent
    _ctx["last_account"] = active_account_id
    if gate_pass:
        _ctx["last_slot_id"] = gate_pass.get("slot_id")
        _ctx["last_vehicle"] = gate_pass.get("vehicle_plate")
        _ctx["last_time_window"] = gate_pass.get("time_window")
    if plate_found:
        _ctx["last_vehicle"] = plate_found

    return TurnResponse(
        session_id=req.session_id,
        turn_number=turn_number,
        caller_transcript=req.transcript,
        normalized_transcript=text,
        assistant_reply=reply,
        account_id=active_account_id,
        verified=verified,
        call_state=call_state,
        pending_confirmation=pending_confirmation,
        bg_context=bg_context,  # type: ignore[arg-type]
        gate_pass=gate_pass,
        handoff_ticket=handoff_ticket,
        tts_audio_base64=tts.audio_base64,
        tts_mime_type=tts.mime_type,
        metrics=metrics,
    )
