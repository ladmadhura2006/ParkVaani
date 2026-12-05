import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.db.database import ensure_session, get_conn, init_db
from app.schemas.sahayak import (
    BargeInRequest,
    ImprovementDecisionRequest,
    McpJsonRpcRequest,
    PinVerifyRequest,
    TurnRequest,
    WhatsAppActionRequest,
)
from app.services import mcp_bridge, self_improve
from app.services.orchestrator import process_voice_turn
from app.services.security import verify_pin_and_caller

router = APIRouter(prefix="/api", tags=["Sahayak"])


def _build_snapshot(session_id: str = "demo-session") -> dict[str, Any]:
    with get_conn() as conn:
        session = dict(ensure_session(conn, session_id))
        slots = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM slots ORDER BY slot_date ASC, id ASC"
            ).fetchall()
        ]
        bookings = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM bookings ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
        ]
        whatsapp_cards = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM whatsapp_notifications ORDER BY created_at DESC"
            ).fetchall()
        ]
        telemetry = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM telemetry_logs WHERE session_id = ? ORDER BY turn_number DESC LIMIT 25",
                (session_id,),
            ).fetchall()
        ]
        for row in telemetry:
            row["tools"] = json.loads(row.pop("tools_json", "[]"))

        handoffs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM handoff_logs ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        ]
        improvement_events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM improvement_events ORDER BY created_at DESC LIMIT 15"
            ).fetchall()
        ]
        improvement_proposals = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM improvement_proposals ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        ]
        kb_versions_count = conn.execute("SELECT COUNT(*) FROM kb_versions").fetchone()[0]

        return {
            "session": session,
            "slots": slots,
            "bookings": bookings,
            "whatsapp_notifications": whatsapp_cards,
            "telemetry": telemetry,
            "handoffs": handoffs,
            "improvement": {
                "events": improvement_events,
                "proposals": improvement_proposals,
                "rollback_available": kb_versions_count > 0,
            },
            "mcp_tools": mcp_bridge.MCP_TOOLS_SPEC,
            "providers": {
                "stt": "Deepgram" if settings.DEEPGRAM_API_KEY else ("Sarvam AI" if settings.SARVAM_API_KEY else "Browser Web Speech"),
                "llm": "Groq" if settings.GROQ_API_KEY else ("Gemini Flash" if settings.GEMINI_API_KEY else ("OpenAI" if settings.OPENAI_API_KEY else "Local Hinglish NLU")),
                "tts": "Cartesia" if settings.CARTESIA_API_KEY else ("ElevenLabs" if settings.ELEVENLABS_API_KEY else "Browser SpeechSynthesis"),
                "whatsapp": "Twilio" if settings.TWILIO_ACCOUNT_SID else ("Webhook" if settings.FAMILY_WEBHOOK_URL else "Simulated Card"),
            },
        }


@router.get("/health")
async def health_check():
    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
    return {"status": "ok", "database": "sqlite_connected", "seeded_slots": count}


@router.get("/state")
async def get_state(session_id: str = "demo-session"):
    return _build_snapshot(session_id)


@router.post("/turn")
async def submit_turn(req: TurnRequest):
    with get_conn() as conn:
        result = await process_voice_turn(conn, req)
    snapshot = _build_snapshot(req.session_id)
    return {"turn": result.model_dump(), "state": snapshot}


@router.post("/whatsapp/respond")
async def whatsapp_respond(req: WhatsAppActionRequest):
    now_iso = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        booking = conn.execute(
            "SELECT * FROM bookings WHERE id = ?", (req.booking_id,)
        ).fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail=f"Booking {req.booking_id} not found")

        status_label = "approved" if req.decision == "approved" else "change_requested"
        note = req.family_note.strip() or (
            "Approved by Priya on WhatsApp"
            if req.decision == "approved"
            else "Priya requested a different time slot"
        )

        conn.execute(
            """
            UPDATE bookings
            SET family_status = ?, family_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (status_label, note, now_iso, req.booking_id),
        )

        if req.notification_id:
            conn.execute(
                """
                UPDATE whatsapp_notifications
                SET approval_status = ?, family_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (status_label, note, now_iso, req.notification_id),
            )
        else:
            conn.execute(
                """
                UPDATE whatsapp_notifications
                SET approval_status = ?, family_note = ?, updated_at = ?
                WHERE booking_id = ?
                """,
                (status_label, note, now_iso, req.booking_id),
            )

    return {"ok": True, "state": _build_snapshot()}


@router.post("/pin/verify")
async def verify_pin(req: PinVerifyRequest):
    pin_ok, caller_ok, err = verify_pin_and_caller(req.pin, req.caller_id, False)
    if not pin_ok:
        raise HTTPException(status_code=403, detail=err or "Invalid PIN")
    with get_conn() as conn:
        ensure_session(conn, req.session_id)
        conn.execute(
            "UPDATE session_state SET pin_verified = 1, caller_verified = ?, updated_at = ? WHERE session_id = ?",
            (1 if caller_ok else 0, datetime.now().isoformat(timespec="seconds"), req.session_id),
        )
    return {"verified": True, "state": _build_snapshot(req.session_id)}


@router.post("/demo/barge-in")
async def record_barge_in(req: BargeInRequest):
    with get_conn() as conn:
        ensure_session(conn, req.session_id)
        conn.execute(
            "UPDATE session_state SET barge_in_count = barge_in_count + 1, updated_at = ? WHERE session_id = ?",
            (datetime.now().isoformat(timespec="seconds"), req.session_id),
        )
    return {"ok": True, "state": _build_snapshot(req.session_id)}


@router.post("/demo/reset")
async def reset_demo(session_id: str = "demo-session"):
    init_db(reset=True)
    return {"ok": True, "state": _build_snapshot(session_id)}


@router.post("/mcp")
async def mcp_jsonrpc_endpoint(req: McpJsonRpcRequest):
    with get_conn() as conn:
        return mcp_bridge.handle_mcp_rpc(conn, req.method, req.params, req.id)


@router.post("/improve/analyze")
async def analyze_improvements(session_id: str = "demo-session"):
    with get_conn() as conn:
        proposal = self_improve.analyze_and_propose(conn)
    return {"proposal": proposal, "state": _build_snapshot(session_id)}


@router.post("/improve/decide")
async def decide_improvement(req: ImprovementDecisionRequest, session_id: str = "demo-session"):
    with get_conn() as conn:
        updated = self_improve.decide_proposal(conn, req.proposal_id, req.decision)
        if updated is None:
            raise HTTPException(status_code=404, detail="Proposal not found")
    return {"proposal": updated, "state": _build_snapshot(session_id)}


@router.post("/improve/rollback")
async def rollback_improvement(session_id: str = "demo-session"):
    with get_conn() as conn:
        ok = self_improve.rollback_last_kb_deploy(conn)
        if not ok:
            raise HTTPException(status_code=400, detail="No deployed KB version available to rollback")
    return {"rolled_back": True, "state": _build_snapshot(session_id)}


@router.websocket("/ws/voice/{session_id}")
async def voice_websocket(websocket: WebSocket, session_id: str):
    await websocket.accept()
    await websocket.send_json({"type": "state", "state": _build_snapshot(session_id)})
    try:
        while True:
            payload = await websocket.receive_json()
            msg_type = payload.get("type", "turn")
            if msg_type == "barge_in":
                with get_conn() as conn:
                    ensure_session(conn, session_id)
                    conn.execute(
                        "UPDATE session_state SET barge_in_count = barge_in_count + 1, updated_at = ? WHERE session_id = ?",
                        (datetime.now().isoformat(timespec="seconds"), session_id),
                    )
                await websocket.send_json({"type": "barge_in_ack", "state": _build_snapshot(session_id)})
                continue

            req = TurnRequest(
                session_id=session_id,
                transcript=payload.get("transcript", ""),
                audio_base64=payload.get("audio_base64"),
                stt_confidence=float(payload.get("stt_confidence", 0.95)),
                pause_ms=int(payload.get("pause_ms", 450)),
                stt_latency_ms=int(payload.get("stt_latency_ms", 90)),
                caller_id=payload.get("caller_id"),
                pin_input=payload.get("pin_input"),
                barge_in=bool(payload.get("barge_in", False)),
                simulate_api_timeout=bool(payload.get("simulate_api_timeout", False)),
                human_agent_available=bool(payload.get("human_agent_available", True)),
            )
            with get_conn() as conn:
                turn_res = await process_voice_turn(conn, req)
            await websocket.send_json(
                {
                    "type": "turn_result",
                    "turn": turn_res.model_dump(),
                    "state": _build_snapshot(session_id),
                }
            )
    except WebSocketDisconnect:
        return
