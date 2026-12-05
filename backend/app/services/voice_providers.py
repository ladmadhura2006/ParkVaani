import base64
import json
import sqlite3
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import settings
from app.services import mcp_bridge, self_improve, tools
from app.schemas.sahayak import ToolTrace


@dataclass
class SttResult:
    transcript: str
    confidence: float
    latency_ms: int
    provider: str


@dataclass
class TtsResult:
    audio_base64: str | None
    mime_type: str | None
    latency_ms: int
    provider: str
    cost_usd: float


@dataclass
class LlmResult:
    reply: str
    tools_executed: list[Any]
    pending_context: dict[str, Any]
    active_booking_id: str | None
    pin_required: bool
    latency_ms: int
    cost_usd: float
    provider: str
    resolved_increment: int = 0
    api_timed_out: bool = False


async def run_stt_if_audio(
    audio_base64: str | None,
    fallback_transcript: str,
    fallback_confidence: float,
    fallback_latency_ms: int,
) -> SttResult:
    if not audio_base64:
        return SttResult(
            transcript=fallback_transcript,
            confidence=fallback_confidence,
            latency_ms=fallback_latency_ms,
            provider="browser_webspeech",
        )

    audio_bytes = base64.b64decode(audio_base64)
    start = time.perf_counter()

    if settings.DEEPGRAM_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    "https://api.deepgram.com/v1/listen?model=nova-2&smart_format=true&language=multi",
                    headers={
                        "Authorization": f"Token {settings.DEEPGRAM_API_KEY}",
                        "Content-Type": "audio/webm",
                    },
                    content=audio_bytes,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    alt = data["results"]["channels"][0]["alternatives"][0]
                    elapsed = int((time.perf_counter() - start) * 1000)
                    return SttResult(
                        transcript=alt.get("transcript", fallback_transcript) or fallback_transcript,
                        confidence=float(alt.get("confidence", fallback_confidence)),
                        latency_ms=elapsed,
                        provider="deepgram_nova2",
                    )
        except Exception:
            pass

    if settings.SARVAM_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    "https://api.sarvam.ai/speech-to-text",
                    headers={"api-subscription-key": settings.SARVAM_API_KEY},
                    files={"file": ("speech.webm", audio_bytes, "audio/webm")},
                    data={"model": "saarika:v2", "language_code": "hi-IN"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    elapsed = int((time.perf_counter() - start) * 1000)
                    return SttResult(
                        transcript=data.get("transcript", fallback_transcript) or fallback_transcript,
                        confidence=0.92,
                        latency_ms=elapsed,
                        provider="sarvam_saarika",
                    )
        except Exception:
            pass

    return SttResult(
        transcript=fallback_transcript,
        confidence=fallback_confidence,
        latency_ms=fallback_latency_ms,
        provider="browser_webspeech",
    )


async def run_tts(text: str, tts_rate: float) -> TtsResult:
    start = time.perf_counter()

    if settings.CARTESIA_API_KEY:
        try:
            speed = "slow" if tts_rate <= 0.85 else "normal"
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    "https://api.cartesia.ai/tts/bytes",
                    headers={
                        "X-API-Key": settings.CARTESIA_API_KEY,
                        "Cartesia-Version": "2024-06-10",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model_id": "sonic-2",
                        "transcript": text,
                        "voice": {"mode": "id", "id": settings.CARTESIA_VOICE_ID, "__experimental_controls": {"speed": speed}},
                        "output_format": {"container": "mp3", "encoding": "mp3", "sample_rate": 44100},
                    },
                )
                if resp.status_code == 200 and resp.content:
                    elapsed = int((time.perf_counter() - start) * 1000)
                    cost = round(len(text) * 0.000015, 6)
                    return TtsResult(
                        audio_base64=base64.b64encode(resp.content).decode("ascii"),
                        mime_type="audio/mpeg",
                        latency_ms=elapsed,
                        provider="cartesia_sonic2",
                        cost_usd=cost,
                    )
        except Exception:
            pass

    if settings.ELEVENLABS_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{settings.ELEVENLABS_VOICE_ID}",
                    headers={
                        "xi-api-key": settings.ELEVENLABS_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json={
                        "text": text,
                        "model_id": "eleven_flash_v2_5",
                        "voice_settings": {"stability": 0.65, "similarity_boost": 0.75, "speed": tts_rate},
                    },
                )
                if resp.status_code == 200 and resp.content:
                    elapsed = int((time.perf_counter() - start) * 1000)
                    cost = round(len(text) * 0.00003, 6)
                    return TtsResult(
                        audio_base64=base64.b64encode(resp.content).decode("ascii"),
                        mime_type="audio/mpeg",
                        latency_ms=elapsed,
                        provider="elevenlabs_flash",
                        cost_usd=cost,
                    )
        except Exception:
            pass

    elapsed = max(8, int((time.perf_counter() - start) * 1000) + 12)
    return TtsResult(
        audio_base64=None,
        mime_type=None,
        latency_ms=elapsed,
        provider="browser_speech_synthesis",
        cost_usd=0.0,
    )


def _detect_service_type(text: str) -> str | None:
    t = text.lower()
    if any(k in t for k in ("blood", "lab", "thyroid", "sugar", "lipid", "cbc", "test", "jaanch")):
        return "lab_visit"
    if any(k in t for k in ("bp", "blood pressure", "vitals", "pressure")):
        return "bp_checkup"
    if any(k in t for k in ("doctor", "physician", "dr.", "clinic", "checkup")):
        return "doctor_checkup"
    if any(k in t for k in ("caregiver", "companion", "helper", "attendant", "nurse")):
        return "caregiver_visit"
    if any(k in t for k in ("pharmacy", "medicine", "refill", "dawai", "dawa", "tablet")):
        return "pharmacy_refill"
    return None


def _match_slot_from_text(text: str, slots: list[dict[str, Any]]) -> dict[str, Any] | None:
    t = text.lower().replace(".", ":").replace(" ", "")
    for slot in slots:
        slot_id_l = slot["id"].lower()
        if slot_id_l in text.lower():
            return slot
        time_str = slot["slot_time"].lower().replace(" ", "")
        time_no_zero = time_str.lstrip("0")
        hour_part = slot["slot_time"].split(":")[0].lstrip("0")
        min_part = slot["slot_time"].split(":")[1].split()[0]
        if time_str in t or time_no_zero in t:
            return slot
        if f"{hour_part}:{min_part}" in t or (min_part == "00" and (f"{hour_part}am" in t or f"{hour_part}pm" in t)):
            return slot
    return None


def _run_local_care_agent(
    conn: sqlite3.Connection,
    session_id: str,
    transcript: str,
    pending_ctx: dict[str, Any],
    pin_verified: bool,
    active_booking_id: str | None,
    simplified_mode: bool,
    simulate_api_timeout: bool = False,
    human_agent_available: bool = True,
) -> LlmResult:
    start = time.perf_counter()
    text = transcript.strip()
    t = text.lower()
    traces: list[Any] = []
    new_ctx = dict(pending_ctx)

    # 0. Human Escalation / Transfer request (Scenario 08)
    if any(
        p in t
        for p in (
            "human",
            "operator",
            "agent se baat",
            "real person",
            "care desk",
            "representative",
            "talk to someone",
            "insaan",
            "manager",
        )
    ):
        handoff, ho_traces = tools.escalate_to_human(
            conn,
            session_id=session_id,
            reason=text[:140],
            human_available=human_agent_available,
        )
        traces.extend(ho_traces)
        self_improve.log_improvement_gap(conn, session_id, text, "escalated_human")
        if human_agent_available:
            reply = (
                f"Certainly Ramesh ji. I am transferring you to our senior care coordinator now "
                f"(Handoff {handoff['id']}) along with a summary of your call and active bookings."
            )
        else:
            reply = (
                f"All human care coordinators are currently assisting other seniors. "
                f"I have logged priority callback {handoff['id']} for within 15 minutes and alerted Priya on WhatsApp with your summary."
            )
        new_ctx["last_reply"] = reply
        elapsed = max(22, int((time.perf_counter() - start) * 1000) + 18)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1)

    # 1. Handle repetition / confusion immediately
    if any(p in t for p in ("repeat", "samajh nahi", "kya bola", "phir se", "dheere", "slowly", "say again")):
        last_reply = new_ctx.get("last_reply")
        if last_reply:
            reply = f"Bilkul, main dheere se dohraata hoon. {last_reply}"
        else:
            reply = "Bilkul Ramesh ji, main dheere bolunga. Aap subah 6:30 AM ya 7:15 AM ka home blood test slot book kar sakte hain. Kaunsa time theek rahega?"
        elapsed = max(18, int((time.perf_counter() - start) * 1000) + 18)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    # 2. Check destructive cancel confirmation step
    if new_ctx.get("awaiting_cancel_confirm"):
        target_booking = new_ctx.pop("awaiting_cancel_confirm")
        if any(w in t for w in ("yes", "haan", "confirm", "kar do", "sure", "ok")):
            if simulate_api_timeout:
                traces.append(
                    ToolTrace(
                        tool_name="cancel_appointment",
                        arguments={"booking_id": target_booking},
                        status="error",
                        result_summary="Upstream scheduling API timed out after 3000ms (no state changed)",
                    )
                )
                reply = (
                    f"The scheduling system timed out before canceling {target_booking}. "
                    "Your booking has NOT been canceled yet. Would you like me to retry or connect you to our care desk?"
                )
                elapsed = max(35, int((time.perf_counter() - start) * 1000) + 25)
                return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", api_timed_out=True)

            booking, t_list, err = tools.cancel_appointment(conn, target_booking, True, "Confirmed by patient")
            traces.extend(t_list)
            reply = (
                f"Done Ramesh ji. Booking {booking['id']} for {booking['slot_time']} is canceled, and Priya has been notified on WhatsApp."
                if booking
                else (err or "I could not find that active booking.")
            )
            new_ctx["last_reply"] = reply
            elapsed = max(24, int((time.perf_counter() - start) * 1000) + 20)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1 if booking else 0)
        else:
            reply = f"Okay Ramesh ji, I have kept booking {target_booking} active and did not cancel it."
            new_ctx["last_reply"] = reply
            elapsed = max(18, int((time.perf_counter() - start) * 1000) + 16)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1)

    # 3. Pending PIN-gated action waiting for verification
    if new_ctx.get("awaiting_pin") and pin_verified:
        action = new_ctx.pop("awaiting_pin")
        target_booking = new_ctx.pop("target_booking_id", active_booking_id or "BK-101")
        if action == "cancel":
            new_ctx["awaiting_cancel_confirm"] = target_booking
            reply = f"PIN verified. Just to confirm before I cancel: should I permanently cancel booking {target_booking}?"
            new_ctx["last_reply"] = reply
            elapsed = max(20, int((time.perf_counter() - start) * 1000) + 18)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")
        elif action == "reschedule":
            target_slot_id = new_ctx.pop("target_slot_id", None)
            if not target_slot_id:
                slots, c_trace = tools.check_slots(conn)
                traces.append(c_trace)
                reply = f"PIN verified! Available slots are {', '.join(s['slot_time'] for s in slots[:3])}. Which time should I move {target_booking} to?"
                new_ctx["awaiting_reschedule_slot"] = target_booking
                elapsed = max(22, int((time.perf_counter() - start) * 1000) + 20)
                return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")
            if simulate_api_timeout:
                traces.append(
                    ToolTrace(
                        tool_name="reschedule_appointment",
                        arguments={"booking_id": target_booking, "new_slot_id": target_slot_id},
                        status="error",
                        result_summary="Upstream scheduling API timed out after 3000ms (original booking preserved)",
                    )
                )
                reply = (
                    f"Sorry, the scheduling API timed out before moving {target_booking}. "
                    "Your original appointment time is still safely unchanged. Should I retry or arrange a human callback?"
                )
                elapsed = max(35, int((time.perf_counter() - start) * 1000) + 25)
                return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", api_timed_out=True)

            booking, t_list, err = tools.reschedule_appointment(conn, target_booking, target_slot_id, True)
            traces.extend(t_list)
            if booking:
                active_booking_id = booking["id"]
                reply = f"PIN verified! Your appointment {booking['id']} is moved to {booking['slot_date']} at {booking['slot_time']}. Priya received an updated WhatsApp card."
            else:
                reply = err or "Could not reschedule that slot."
            new_ctx["last_reply"] = reply
            elapsed = max(24, int((time.perf_counter() - start) * 1000) + 22)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1 if booking else 0)

    # 4. Handle awaiting fasting confirmation
    if new_ctx.get("awaiting_fasting"):
        fasting_yes = any(w in t for w in ("yes", "haan", "ha ", "fasting", "khali pet", "empty", "sugar", "lipid", "thyroid", "subah", "morning"))
        fasting_no = any(w in t for w in ("no", "nahi", "non-fasting", "normal", "khana"))
        if fasting_yes or fasting_no:
            is_fasting = fasting_yes and not fasting_no
            new_ctx.pop("awaiting_fasting", None)
            new_ctx["fasting_required"] = is_fasting
            slots, c_trace = tools.check_slots(conn, "lab_visit", fasting_required=is_fasting)
            traces.append(c_trace)
            if slots:
                top = slots[:2]
                slot_text = " or ".join(f"{s['slot_time']} ({s['provider_name']})" for s in top)
                if is_fasting:
                    reply = f"Ji bilkul, fasting test ke liye main early morning slots prioritize kar raha hoon. Kal ke liye {slot_text} available hain. Kaunsa slot book karoon?"
                else:
                    reply = f"Theek hai, non-fasting test ke liye {slot_text} available hain. Kaunsa slot book karoon?"
            else:
                reply = "Abhi koi lab slot khali nahi hai. Kya main doctor ya BP checkup slots check karoon?"
            new_ctx["last_reply"] = reply
            elapsed = max(22, int((time.perf_counter() - start) * 1000) + 20)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    # 5. Detect Cancel intent (PIN + destructive confirmation)
    if any(w in t for w in ("cancel", "hatao", "band karo", "radd")):
        target_booking = active_booking_id or "BK-101"
        if "bp" in t:
            row = conn.execute("SELECT id FROM bookings WHERE service_type = 'bp_checkup' AND status != 'canceled' ORDER BY created_at DESC LIMIT 1").fetchone()
            if row:
                target_booking = row["id"]
        elif "lab" in t or "blood" in t:
            row = conn.execute("SELECT id FROM bookings WHERE service_type = 'lab_visit' AND status != 'canceled' ORDER BY created_at DESC LIMIT 1").fetchone()
            if row:
                target_booking = row["id"]

        if not pin_verified:
            new_ctx["awaiting_pin"] = "cancel"
            new_ctx["target_booking_id"] = target_booking
            reply = f"I can cancel booking {target_booking}. For your security, please share your 4-digit care PIN (demo PIN: 1948)."
            new_ctx["last_reply"] = reply
            elapsed = max(20, int((time.perf_counter() - start) * 1000) + 18)
            return LlmResult(reply, traces, new_ctx, active_booking_id, True, elapsed, 0.0, "sahayak_local_nlu")

        new_ctx["awaiting_cancel_confirm"] = target_booking
        reply = f"Before I cancel {target_booking}, please confirm: are you sure you want to cancel this appointment?"
        new_ctx["last_reply"] = reply
        elapsed = max(20, int((time.perf_counter() - start) * 1000) + 18)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    # 6. Detect Reschedule / Change / Shift intent
    if any(w in t for w in ("reschedule", "change", "shift", "move", "badal", "doosra time")):
        target_booking = active_booking_id or "BK-101"
        booking_row = conn.execute("SELECT * FROM bookings WHERE id = ? AND status != 'canceled'", (target_booking,)).fetchone()
        if not booking_row:
            booking_row = conn.execute("SELECT * FROM bookings WHERE status != 'canceled' ORDER BY created_at DESC LIMIT 1").fetchone()
        target_booking = booking_row["id"] if booking_row else "BK-101"

        all_slots, c_trace = tools.check_slots(conn, booking_row["service_type"] if booking_row else None)
        traces.append(c_trace)
        chosen_slot = _match_slot_from_text(t, all_slots)

        if not pin_verified:
            new_ctx["awaiting_pin"] = "reschedule"
            new_ctx["target_booking_id"] = target_booking
            if chosen_slot:
                new_ctx["target_slot_id"] = chosen_slot["id"]
                reply = f"Ji bilkul, main {target_booking} ko {chosen_slot['slot_time']} par shift kar dunga. Pehle security ke liye apna 4-digit care PIN batayein (1948)."
            else:
                options = ", ".join(s["slot_time"] for s in all_slots[:3])
                reply = f"Main {target_booking} reschedule kar sakta hoon ({options} available hain). Security ke liye apna 4-digit PIN (1948) aur naya time batayein."
            new_ctx["last_reply"] = reply
            elapsed = max(22, int((time.perf_counter() - start) * 1000) + 20)
            return LlmResult(reply, traces, new_ctx, active_booking_id, True, elapsed, 0.0, "sahayak_local_nlu")

        if chosen_slot:
            if simulate_api_timeout:
                traces.append(
                    ToolTrace(
                        tool_name="reschedule_appointment",
                        arguments={"booking_id": target_booking, "new_slot_id": chosen_slot["id"]},
                        status="error",
                        result_summary="Upstream scheduling API timed out after 3000ms (no state changed)",
                    )
                )
                reply = (
                    f"The scheduling system timed out before moving {target_booking}. "
                    "No changes were saved yet — would you like me to retry or connect you to a human coordinator?"
                )
                elapsed = max(35, int((time.perf_counter() - start) * 1000) + 25)
                return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", api_timed_out=True)

            booking, t_list, err = tools.reschedule_appointment(conn, target_booking, chosen_slot["id"], True)
            traces.extend(t_list)
            reply = (
                f"Done! Booking {booking['id']} is rescheduled to {booking['slot_date']} at {booking['slot_time']}. Priya's WhatsApp card is updated."
                if booking
                else (err or "That slot is unavailable.")
            )
            new_ctx["last_reply"] = reply
            elapsed = max(24, int((time.perf_counter() - start) * 1000) + 22)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1 if booking else 0)
        else:
            options = ", ".join(s["slot_time"] for s in all_slots[:3])
            reply = f"Which new slot would you prefer for {target_booking}? Available times: {options}."
            new_ctx["last_reply"] = reply
            elapsed = max(24, int((time.perf_counter() - start) * 1000) + 22)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    # 7. Select a specific open time/slot to book (via MCP tool dispatch!)
    all_open_slots, _ = tools.check_slots(conn)
    matched_slot = _match_slot_from_text(t, all_open_slots)
    if matched_slot and any(w in t for w in ("book", "confirm", "haan", "yes", "theek", "kar do", "lena", "slot", "am", "pm", "baje")):
        if simulate_api_timeout:
            traces.append(
                ToolTrace(
                    tool_name="mcp:sahayak_book_appointment",
                    arguments={"slot_id": matched_slot["id"]},
                    status="error",
                    result_summary="Booking API timed out after 3000ms; slot was NOT locked",
                )
            )
            reply = (
                f"Sorry Ramesh ji, our booking API timed out while trying to reserve {matched_slot['slot_time']}. "
                "I did NOT confirm the appointment so you won't be misled. Would you like me to retry or schedule a human callback?"
            )
            elapsed = max(35, int((time.perf_counter() - start) * 1000) + 25)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", api_timed_out=True)

        is_fasting = bool(new_ctx.get("fasting_required", matched_slot["is_fasting_friendly"] == 1))
        mcp_res = mcp_bridge.handle_mcp_rpc(
            conn,
            "tools/call",
            {
                "name": "sahayak_book_appointment",
                "arguments": {
                    "slot_id": matched_slot["id"],
                    "fasting_required": is_fasting,
                    "notes": "Booked via Sahayak Voice Call (MCP)",
                },
            },
        )
        mcp_payload = json.loads(mcp_res["result"]["content"][0]["text"])
        booking = mcp_payload.get("booking")
        err = mcp_payload.get("error")
        if booking:
            active_booking_id = booking["id"]
            new_ctx["last_service"] = booking["service_type"]
            label = tools.SERVICE_LABELS.get(booking["service_type"], booking["service_type"])
            traces.append(
                ToolTrace(
                    tool_name="mcp:sahayak_book_appointment",
                    arguments={"slot_id": matched_slot["id"], "fasting_required": is_fasting},
                    status="ok",
                    result_summary=f"Booked {booking['id']} ({label} at {booking['slot_time']}) & dispatched WhatsApp card",
                )
            )
            fasting_tip = " Yaad rakhein, test se 8 ghante pehle sirf paani le sakte hain." if is_fasting else ""
            reply = (
                f"Shukriya Ramesh ji! Aapka {label} ({booking['id']}) {booking['slot_date']} ko "
                f"{booking['slot_time']} par {booking['provider_name']} ke saath book ho gaya hai. "
                f"Maine Priya ko WhatsApp approval card bhej diya hai.{fasting_tip}"
            )
        else:
            traces.append(
                ToolTrace(
                    tool_name="mcp:sahayak_book_appointment",
                    arguments={"slot_id": matched_slot["id"]},
                    status="blocked",
                    result_summary=str(err),
                )
            )
            reply = err or "Sorry, that slot could not be booked."
        new_ctx["last_reply"] = reply
        elapsed = max(26, int((time.perf_counter() - start) * 1000) + 24)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1 if booking else 0)

    # Check if user tried to book an already-booked slot
    booked_slots = [dict(r) for r in conn.execute("SELECT * FROM slots WHERE is_booked = 1").fetchall()]
    matched_booked = _match_slot_from_text(t, booked_slots)
    if matched_booked and any(w in t for w in ("book", "chahiye", "kar do", "slot")):
        _, t_list, err = tools.book_appointment(conn, matched_booked["id"])
        traces.extend(t_list)
        open_same, c_trace = tools.check_slots(conn, matched_booked["service_type"])
        traces.append(c_trace)
        alts = ", ".join(s["slot_time"] for s in open_same[:2])
        reply = f"{err} Hamare paas {alts} slots available hain — kaunsa book karoon?"
        new_ctx["last_reply"] = reply
        elapsed = max(24, int((time.perf_counter() - start) * 1000) + 20)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    # 8. Detect new service booking / slot inquiry
    service_type = _detect_service_type(t)
    if service_type == "lab_visit":
        explicit_fasting = any(w in t for w in ("fasting", "khali pet", "khaali pet", "empty stomach", "sugar", "lipid"))
        explicit_non_fasting = any(w in t for w in ("non-fasting", "normal", "no fasting"))
        if not explicit_fasting and not explicit_non_fasting:
            new_ctx["awaiting_fasting"] = True
            reply = "Ji zaroor, main home blood test book kar deta hoon. Pehle ek chhota sa sawaal: kya yeh fasting test hai (khali pet), taaki main subah ke early slots dikha sakoon?"
            new_ctx["last_reply"] = reply
            elapsed = max(20, int((time.perf_counter() - start) * 1000) + 18)
            return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

        is_fasting = explicit_fasting and not explicit_non_fasting
        new_ctx["fasting_required"] = is_fasting
        slots, c_trace = tools.check_slots(conn, "lab_visit", fasting_required=is_fasting)
        traces.append(c_trace)
        top = slots[:2]
        slot_str = " aur ".join(f"{s['slot_time']} ({s['provider_name']})" for s in top)
        reply = f"Fasting blood test ke liye subah ke best slots hain: {slot_str}. Kaunsa slot book karoon?"
        new_ctx["last_reply"] = reply
        elapsed = max(24, int((time.perf_counter() - start) * 1000) + 20)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    if service_type:
        slots, c_trace = tools.check_slots(conn, service_type)
        traces.append(c_trace)
        label = tools.SERVICE_LABELS.get(service_type, service_type)
        if slots:
            slot_str = " ya ".join(f"{s['slot_time']} ({s['provider_name']})" for s in slots[:2])
            reply = f"{label} ke liye kal {slot_str} available hain. Kaunsa time book karoon?"
        else:
            reply = f"Abhi {label} ke liye koi free slot nahi hai."
        new_ctx["last_reply"] = reply
        elapsed = max(22, int((time.perf_counter() - start) * 1000) + 18)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")

    # 9. Check status / existing bookings via MCP context reader
    if any(w in t for w in ("status", "my booking", "appointment", "kya book", "meri booking")):
        mcp_res = mcp_bridge.handle_mcp_rpc(
            conn, "tools/call", {"name": "sahayak_get_patient_summary", "arguments": {}}
        )
        rows = json.loads(mcp_res["result"]["content"][0]["text"]).get("active_bookings", [])
        active_rows = [r for r in rows if r["status"] != "canceled"][:2]
        traces.append(
            ToolTrace(
                tool_name="mcp:sahayak_get_patient_summary",
                arguments={},
                status="ok",
                result_summary=f"Retrieved {len(active_rows)} active booking(s) via MCP",
            )
        )
        if active_rows:
            summary = "; ".join(f"{r['id']}: {tools.SERVICE_LABELS.get(r['service_type'], r['service_type'])} at {r['slot_time']} ({r['family_status']})" for r in active_rows)
            reply = f"Aapki active bookings hain: {summary}."
        else:
            reply = "Abhi aapki koi active booking nahi hai. Kya aap lab test, BP checkup, ya pharmacy refill book karna chahenge?"
        new_ctx["last_reply"] = reply
        elapsed = max(18, int((time.perf_counter() - start) * 1000) + 16)
        return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu", resolved_increment=1)

    # 10. Greeting vs Out-of-KB Grounded Refusal (Scenario 02)
    greetings = ("hello", "hi", "namaste", "hey", "good morning", "good evening", "kya haal", "help")
    if any(t == g or t.startswith(g + " ") for g in greetings) and len(t.split()) <= 4:
        reply = (
            "Namaste Ramesh ji! Main Sahayak hoon. Main aapka home blood test, BP checkup, doctor visit, ya dawai refill book kar sakta hoon. Aapko kya seva chahiye?"
        )
    else:
        self_improve.log_improvement_gap(conn, session_id, text, "kb_miss")
        traces.append(
            ToolTrace(
                tool_name="kb_grounding_check",
                arguments={"query": text[:80]},
                status="blocked",
                result_summary="Out-of-KB query logged for Self-Improvement review; refused to hallucinate",
            )
        )
        reply = (
            "I don't have verified information on that in my approved care knowledge base, so I won't guess. "
            "Would you like me to connect you to our human care coordinator or help book a lab or doctor visit?"
        )

    new_ctx["last_reply"] = reply
    elapsed = max(16, int((time.perf_counter() - start) * 1000) + 15)
    return LlmResult(reply, traces, new_ctx, active_booking_id, False, elapsed, 0.0, "sahayak_local_nlu")


async def run_care_llm(
    conn: sqlite3.Connection,
    session_id: str,
    transcript: str,
    pending_ctx: dict[str, Any],
    pin_verified: bool,
    active_booking_id: str | None,
    simplified_mode: bool,
    simulate_api_timeout: bool = False,
    human_agent_available: bool = True,
) -> LlmResult:
    """Use configured fast LLM (Gemini / Groq / OpenAI) with strict tool execution, or local fallback."""
    if simulate_api_timeout or not (settings.GEMINI_API_KEY or settings.GROQ_API_KEY or settings.OPENAI_API_KEY):
        return _run_local_care_agent(
            conn,
            session_id,
            transcript,
            pending_ctx,
            pin_verified,
            active_booking_id,
            simplified_mode,
            simulate_api_timeout=simulate_api_timeout,
            human_agent_available=human_agent_available,
        )

    start = time.perf_counter()
    open_slots = [dict(r) for r in conn.execute("SELECT id, service_type, provider_name, slot_date, slot_time, is_fasting_friendly, price_inr FROM slots WHERE is_booked = 0").fetchall()]
    active_bookings = [dict(r) for r in conn.execute("SELECT id, slot_id, service_type, provider_name, slot_date, slot_time, status, family_status FROM bookings WHERE status != 'canceled'").fetchall()]

    system_prompt = (
        "You are Sahayak, a warm, respectful Indian senior care coordinator fluent in English and Hinglish. "
        f"Patient: {settings.DEFAULT_PATIENT_NAME}. Caregiver: {settings.DEFAULT_CAREGIVER_NAME}. "
        f"PIN verified for reschedule/cancel: {pin_verified}. "
        f"Simplified slow speech mode: {simplified_mode}. "
        "Rules:\n"
        "1. Never invent slots, policies, or medical facts. If unsure, refuse to guess and offer human handoff.\n"
        "2. Before booking a lab/blood test, verify whether fasting is required and prioritize is_fasting_friendly=1 early morning slots.\n"
        "3. Require PIN verification before calling reschedule_appointment or cancel_appointment (demo PIN: 1948).\n"
        "4. Respond in 1-2 short, warm sentences suitable for voice playback.\n"
        f"AVAILABLE_SLOTS: {json.dumps(open_slots)}\n"
        f"ACTIVE_BOOKINGS: {json.dumps(active_bookings)}\n"
        f"PENDING_CONTEXT: {json.dumps(pending_ctx)}"
    )

    tool_defs = [
        {
            "type": "function",
            "function": {
                "name": "check_slots",
                "description": "List available healthcare slots from the database.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "service_type": {"type": "string", "enum": ["lab_visit", "bp_checkup", "doctor_checkup", "caregiver_visit", "pharmacy_refill"]},
                        "fasting_required": {"type": "boolean"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "book_appointment",
                "description": "Book an available slot ID from AVAILABLE_SLOTS and trigger family WhatsApp approval.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "slot_id": {"type": "string"},
                        "fasting_required": {"type": "boolean"},
                        "notes": {"type": "string"},
                    },
                    "required": ["slot_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "reschedule_appointment",
                "description": "Reschedule an active booking to a new available slot ID (requires PIN verified).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "booking_id": {"type": "string"},
                        "new_slot_id": {"type": "string"},
                    },
                    "required": ["booking_id", "new_slot_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "cancel_appointment",
                "description": "Cancel an active booking (requires PIN verified).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "booking_id": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["booking_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "escalate_to_human",
                "description": "Transfer to a human care coordinator with call summary or queue callback if unavailable.",
                "parameters": {
                    "type": "object",
                    "properties": {"reason": {"type": "string"}},
                    "required": ["reason"],
                },
            },
        },
    ]

    def _exec_tool(name: str, args: dict[str, Any]) -> tuple[str, list[Any], bool, str | None, int]:
        nonlocal active_booking_id
        if name == "check_slots":
            rows, tr = tools.check_slots(conn, args.get("service_type"), bool(args.get("fasting_required", False)))
            return json.dumps(rows[:5]), [tr], False, active_booking_id, 0
        if name == "book_appointment":
            bk, trs, err = tools.book_appointment(
                conn,
                args.get("slot_id", ""),
                fasting_required=bool(args.get("fasting_required", False)),
                fasting_confirmed=bool(args.get("fasting_required", False)),
                notes=str(args.get("notes", "")),
            )
            if bk:
                active_booking_id = bk["id"]
                return json.dumps(bk), trs, False, active_booking_id, 1
            return json.dumps({"error": err}), trs, False, active_booking_id, 0
        if name == "reschedule_appointment":
            bk, trs, err = tools.reschedule_appointment(conn, args.get("booking_id", ""), args.get("new_slot_id", ""), pin_verified)
            if err == "PIN_REQUIRED":
                return json.dumps({"error": "PIN_REQUIRED"}), trs, True, active_booking_id, 0
            if bk:
                active_booking_id = bk["id"]
                return json.dumps(bk), trs, False, active_booking_id, 1
            return json.dumps({"error": err}), trs, False, active_booking_id, 0
        if name == "cancel_appointment":
            bk, trs, err = tools.cancel_appointment(conn, args.get("booking_id", ""), pin_verified, str(args.get("reason", "Patient request")))
            if err == "PIN_REQUIRED":
                return json.dumps({"error": "PIN_REQUIRED"}), trs, True, active_booking_id, 0
            if bk:
                return json.dumps(bk), trs, False, active_booking_id, 1
            return json.dumps({"error": err}), trs, False, active_booking_id, 0
        if name == "escalate_to_human":
            ho, trs = tools.escalate_to_human(conn, session_id, str(args.get("reason", "Patient requested human")), human_agent_available)
            return json.dumps(ho), trs, False, active_booking_id, 1
        return json.dumps({"error": "Unknown tool"}), [], False, active_booking_id, 0

    try:
        if settings.GROQ_API_KEY:
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {"Authorization": f"Bearer {settings.GROQ_API_KEY}", "Content-Type": "application/json"}
            model = settings.GROQ_MODEL
            provider_name = f"groq_{model}"
            cost_per_1k = 0.00059
        elif settings.GEMINI_API_KEY:
            url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            headers = {"Authorization": f"Bearer {settings.GEMINI_API_KEY}", "Content-Type": "application/json"}
            model = settings.GEMINI_MODEL
            provider_name = f"gemini_{model}"
            cost_per_1k = 0.00015
        else:
            url = "https://api.openai.com/v1/chat/completions"
            headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}", "Content-Type": "application/json"}
            model = settings.OPENAI_MODEL
            provider_name = f"openai_{model}"
            cost_per_1k = 0.0003

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": transcript},
        ]
        all_traces: list[Any] = []
        pin_req = False
        total_tokens = 0
        resolved_inc = 0

        async with httpx.AsyncClient(timeout=10.0) as client:
            for _ in range(2):
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "model": model,
                        "messages": messages,
                        "tools": tool_defs,
                        "temperature": 0.2,
                        "max_tokens": 180,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                total_tokens += int(data.get("usage", {}).get("total_tokens", 350))
                choice = data["choices"][0]["message"]
                tool_calls = choice.get("tool_calls") or []
                if not tool_calls:
                    reply = (choice.get("content") or "").strip() or "Main aapki madad ke liye tayyar hoon."
                    elapsed = int((time.perf_counter() - start) * 1000)
                    cost = round((total_tokens / 1000.0) * cost_per_1k, 6)
                    new_ctx = dict(pending_ctx)
                    new_ctx["last_reply"] = reply
                    return LlmResult(reply, all_traces, new_ctx, active_booking_id, pin_req, elapsed, cost, provider_name, resolved_increment=resolved_inc)

                messages.append(choice)
                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                    tool_out, trs, needs_pin, active_booking_id, inc = _exec_tool(fn_name, fn_args)
                    all_traces.extend(trs)
                    resolved_inc += inc
                    if needs_pin:
                        pin_req = True
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": tool_out})

    except Exception:
        pass

    return _run_local_care_agent(
        conn,
        session_id,
        transcript,
        pending_ctx,
        pin_verified,
        active_booking_id,
        simplified_mode,
        simulate_api_timeout=simulate_api_timeout,
        human_agent_available=human_agent_available,
    )
