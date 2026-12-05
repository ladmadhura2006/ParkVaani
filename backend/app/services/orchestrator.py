import json
import sqlite3
from datetime import datetime
from uuid import uuid4

from app.db.database import ensure_session
from app.schemas.sahayak import (
    CostTelemetry,
    LatencyBreakdown,
    PacingState,
    SecurityStatus,
    TurnRequest,
    TurnResponse,
)
from app.services.faq_cache import lookup_faq_cache
from app.services.pacing import simplify_for_senior, update_pacing_state
from app.services.security import check_input_guardrails, verify_pin_and_caller
from app.services.voice_providers import run_care_llm, run_stt_if_audio, run_tts


async def process_voice_turn(conn: sqlite3.Connection, req: TurnRequest) -> TurnResponse:
    session = ensure_session(conn, req.session_id)
    turn_number = int(session["turn_count"]) + 1
    pending_ctx = json.loads(session["pending_context_json"] or "{}")

    # 1. STT stage
    stt_res = await run_stt_if_audio(
        req.audio_base64,
        req.transcript,
        req.stt_confidence,
        req.stt_latency_ms,
    )
    transcript = stt_res.transcript.strip()

    # 2. Adaptive Pacing & Hesitation Engine
    pacing: PacingState = update_pacing_state(
        transcript=transcript,
        stt_confidence=stt_res.confidence,
        pause_ms=req.pause_ms,
        prev_rate=float(session["tts_rate"]),
        prev_hesitation_score=int(session["hesitation_score"]),
        prev_clear_streak=int(session["clear_streak"]),
    )

    # 3. Security Guardrails (injection + slot tampering + cross-patient privacy + PIN)
    guard = check_input_guardrails(transcript, req.pin_input)
    pin_verified = bool(session["pin_verified"])
    caller_verified = bool(session["caller_verified"])
    guardrail_status = guard.status
    blocked_reason = guard.reason
    active_booking_id = session["active_booking_id"]

    if guard.safe:
        pin_ok, caller_ok, pin_err = verify_pin_and_caller(
            guard.extracted_pin, req.caller_id, pin_verified
        )
        caller_verified = caller_ok
        if pin_ok and not pin_verified and guard.extracted_pin:
            pin_verified = True
            guardrail_status = "PIN_VERIFIED"
        elif pin_err:
            guardrail_status = "PIN_REQUIRED"
            blocked_reason = pin_err

    tools_executed = []
    cache_hit = False
    llm_ms = 0
    llm_cost = 0.0
    provider_llm = "guardrail_short_circuit"
    resolved_increment = 0

    if not guard.safe:
        if guard.status == "PRIVACY_BLOCKED":
            assistant_reply = (
                "For patient privacy and safety, I cannot access or share another customer's medical or booking records. "
                "I can only help with Ramesh Sharma's care appointments."
            )
        else:
            assistant_reply = (
                f"I cannot process that request. {guard.reason} "
                "I can only book, reschedule, or cancel verified clinic and home-care slots."
            )
    elif guardrail_status == "PIN_REQUIRED" and blocked_reason:
        assistant_reply = blocked_reason
    else:
        # 4. Fast FAQ / Cache Lookup ($0 LLM cost)
        has_pending = bool(
            pending_ctx.get("awaiting_fasting")
            or pending_ctx.get("awaiting_pin")
            or pending_ctx.get("awaiting_cancel_confirm")
        )
        faq_hit = lookup_faq_cache(conn, transcript, has_pending_flow=has_pending)
        if faq_hit is not None:
            cache_hit = True
            llm_ms = 2
            llm_cost = 0.0
            provider_llm = f"faq_cache:{faq_hit.faq_id}"
            assistant_reply = faq_hit.answer_simple if pacing.simplified_mode else faq_hit.answer_normal
            resolved_increment = 1
        else:
            # 5. LLM + Strictly Validated Tool Calling / MCP / Resilience
            llm_res = await run_care_llm(
                conn=conn,
                session_id=req.session_id,
                transcript=transcript,
                pending_ctx=pending_ctx,
                pin_verified=pin_verified,
                active_booking_id=active_booking_id,
                simplified_mode=pacing.simplified_mode,
                simulate_api_timeout=req.simulate_api_timeout,
                human_agent_available=req.human_agent_available,
            )
            assistant_reply = llm_res.reply
            tools_executed = llm_res.tools_executed
            pending_ctx = llm_res.pending_context
            active_booking_id = llm_res.active_booking_id
            llm_ms = llm_res.latency_ms
            llm_cost = llm_res.cost_usd
            provider_llm = llm_res.provider
            resolved_increment = llm_res.resolved_increment
            if llm_res.pin_required:
                guardrail_status = "PIN_REQUIRED"
            elif llm_res.api_timed_out:
                guardrail_status = "API_TIMEOUT"

    assistant_reply = simplify_for_senior(assistant_reply, pacing.simplified_mode)

    # 6. TTS Stage
    tts_res = await run_tts(assistant_reply, pacing.tts_rate)
    turn_cost = round(llm_cost + tts_res.cost_usd, 6)
    total_call_cost = round(float(session["total_call_cost_usd"]) + turn_cost, 6)
    resolved_calls = int(session["resolved_calls"]) + resolved_increment
    cost_per_resolved = round(total_call_cost / max(1, resolved_calls), 6) if resolved_calls > 0 else total_call_cost
    total_ms = stt_res.latency_ms + llm_ms + tts_res.latency_ms
    barge_in_count = int(session["barge_in_count"]) + (1 if req.barge_in else 0)

    now_iso = datetime.now().isoformat(timespec="seconds")
    turn_id = f"TURN-{uuid4().hex[:6].upper()}"

    conn.execute(
        """
        UPDATE session_state
        SET pin_verified = ?, caller_verified = ?, tts_rate = ?, pace_label = ?,
            simplified_mode = ?, hesitation_score = ?, clear_streak = ?,
            total_call_cost_usd = ?, resolved_calls = ?, barge_in_count = ?, turn_count = ?,
            active_booking_id = ?, pending_context_json = ?, updated_at = ?
        WHERE session_id = ?
        """,
        (
            1 if pin_verified else 0,
            1 if caller_verified else 0,
            pacing.tts_rate,
            pacing.pace_label,
            1 if pacing.simplified_mode else 0,
            pacing.hesitation_score,
            pacing.clear_streak,
            total_call_cost,
            resolved_calls,
            barge_in_count,
            turn_number,
            active_booking_id,
            json.dumps(pending_ctx),
            now_iso,
            req.session_id,
        ),
    )

    conn.execute(
        """
        INSERT INTO telemetry_logs (
            id, session_id, turn_number, user_transcript, assistant_reply,
            stt_ms, llm_ms, tts_ms, total_ms, turn_cost_usd, cache_hit,
            guardrail_status, tts_rate, pace_label, simplified_mode, barge_in,
            provider_stt, provider_llm, provider_tts, tools_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            turn_id,
            req.session_id,
            turn_number,
            transcript,
            assistant_reply,
            stt_res.latency_ms,
            llm_ms,
            tts_res.latency_ms,
            total_ms,
            turn_cost,
            1 if cache_hit else 0,
            guardrail_status,
            pacing.tts_rate,
            pacing.pace_label,
            1 if pacing.simplified_mode else 0,
            1 if req.barge_in else 0,
            stt_res.provider,
            provider_llm,
            tts_res.provider,
            json.dumps([t.model_dump() for t in tools_executed]),
            now_iso,
        ),
    )

    return TurnResponse(
        session_id=req.session_id,
        turn_id=turn_id,
        user_transcript=transcript,
        assistant_reply=assistant_reply,
        tts_audio_base64=tts_res.audio_base64,
        tts_mime_type=tts_res.mime_type,
        pacing=pacing,
        security=SecurityStatus(
            guardrail_status=guardrail_status,  # type: ignore[arg-type]
            pin_verified=pin_verified,
            caller_verified=caller_verified,
            blocked_reason=blocked_reason,
        ),
        latency=LatencyBreakdown(
            stt_ms=stt_res.latency_ms,
            llm_ms=llm_ms,
            tts_ms=tts_res.latency_ms,
            total_ms=total_ms,
        ),
        cost=CostTelemetry(
            turn_cost_usd=turn_cost,
            total_call_cost_usd=total_call_cost,
            resolved_calls=resolved_calls,
            cost_per_resolved_call_usd=cost_per_resolved,
            cache_hit=cache_hit,
            provider_stt=stt_res.provider,
            provider_llm=provider_llm,
            provider_tts=tts_res.provider,
        ),
        tools_executed=tools_executed,
        active_booking_id=active_booking_id,
    )
