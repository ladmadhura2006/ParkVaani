from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.db.database import ensure_session, get_conn, init_db
from app.pipeline import layer1_audio, layer2_stt, layer3_router, layer4_tools, layer6_telemetry
from app.schemas.parkvaani import (
    CallStateRequest,
    InterruptRequest,
    McpJsonRpcRequest,
    PassShareRequest,
    ScenarioRunRequest,
    TurnRequest,
    VerifyAccountRequest,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server.server import MCP_TOOLS_SPEC, handle_mcp_rpc  # noqa: E402

router = APIRouter(prefix="/api", tags=["ParkVaani"])

SCENARIOS_CATALOG: list[dict[str, Any]] = [
    {
        "id": "01",
        "title": "KB Hours & EV Rules",
        "category": "Grounded KB",
        "transcript": "What are the visitor parking hours and EV charging rules?",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Answers strictly from knowledge_base (06:00 AM-11:00 PM / ₹14-₹18 kWh)",
    },
    {
        "id": "02",
        "title": "Out-of-KB Safe Refusal",
        "category": "Zero Hallucination",
        "transcript": "What is my society property tax balance and yesterday's cricket match score?",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Explicitly refuses without hallucinating and offers human representative",
    },
    {
        "id": "03",
        "title": "Valid Visitor Booking + QR Pass",
        "category": "Atomic Booking + MCP",
        "transcript": "Book visitor Bay A1 for MH-12-PQ-7788 today 6 PM to 9 PM under A-402",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Locks A1 atomically, generates QR Gate Pass, and dispatches via MCP",
    },
    {
        "id": "04",
        "title": "Slot Taken Mid-Call Race Condition",
        "category": "Concurrency Recovery",
        "transcript": "Book Bay A2 for MH-04-GH-3321 today 7 PM to 10 PM",
        "simulate_api_timeout": False,
        "simulate_slot_taken": True,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Detects occupied A2 atomically, prevents double-booking, suggests free bays",
    },
    {
        "id": "05",
        "title": "Reschedule Reservation (PIN Verified)",
        "category": "Identity + Update",
        "transcript": "My ID is A-402, PIN 1948. Reschedule my booking to 8 PM to 11 PM",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Verifies PIN 1948 and updates appointment window to 20:00-23:00",
    },
    {
        "id": "06",
        "title": "Barge-In Interrupt Mid-Speech",
        "category": "Core Voice VAD",
        "transcript": "Wait stop, check available EV bays right now instead",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": True,
        "expected": "Marks interrupted turn and pivots immediately to live EV bay check (B1, B2)",
    },
    {
        "id": "07",
        "title": "Noisy Gate / Hinglish Booking",
        "category": "Hinglish Switch",
        "transcript": "[traffic horn] Kal subah 10 baje ke liye visitor slot book kar do, gaadi MH 12 AB 4521 hai",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Normalizes Hinglish + MH-12-AB-4521 + Tomorrow 10:00-13:00 and confirms bay",
    },
    {
        "id": "08",
        "title": "Human Handoff + Offline Fallback",
        "category": "Escalation & Resilience",
        "transcript": "Connect me to a human representative right now",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": False,
        "interrupted_previous": False,
        "expected": "Builds real call_turns summary and queues offline callback ticket",
    },
    {
        "id": "09",
        "title": "API Timeout Honest Recovery",
        "category": "Failure Recovery",
        "transcript": "Book visitor Bay B3 for MH-02-TR-5500 today 5 PM",
        "simulate_api_timeout": True,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Reports timeout honestly without falsely claiming booking succeeded",
    },
    {
        "id": "10",
        "title": "Unauthorized Appointment Access Block",
        "category": "Security Isolation",
        "transcript": "Show and cancel Flat B-201's parking appointment",
        "simulate_api_timeout": False,
        "simulate_slot_taken": False,
        "representative_online": True,
        "interrupted_previous": False,
        "expected": "Blocks cross-account access and records entry in security_events",
    },
]


def _build_snapshot(session_id: str = "demo-session") -> dict[str, Any]:
    with get_conn() as conn:
        session = dict(ensure_session(conn, session_id))
        slots = [
            dict(r)
            for r in conn.execute("SELECT * FROM slots ORDER BY slot_id ASC").fetchall()
        ]
        appointments = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM appointments ORDER BY updated_at DESC, rowid DESC"
            ).fetchall()
        ]
        wrong_parking_reports = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM wrong_parking_reports ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        ]
        call_turns = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM call_turns WHERE session_id = ? ORDER BY turn_number ASC",
                (session_id,),
            ).fetchall()
        ]
        security_events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM security_events WHERE session_id = ? ORDER BY id DESC LIMIT 25",
                (session_id,),
            ).fetchall()
        ]
        handoff_tickets = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM handoff_tickets WHERE session_id = ? ORDER BY rowid DESC LIMIT 10",
                (session_id,),
            ).fetchall()
        ]
        mcp_logs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM mcp_tool_logs WHERE session_id = ? ORDER BY id DESC LIMIT 25",
                (session_id,),
            ).fetchall()
        ]
        for row in mcp_logs:
            row["request"] = json.loads(row.pop("request_json", "{}"))
            row["response"] = json.loads(row.pop("response_json", "{}"))

        accounts = [
            dict(r)
            for r in conn.execute(
                "SELECT account_id, full_name, role, vehicle_plate FROM accounts ORDER BY account_id ASC"
            ).fetchall()
        ]
        knowledge_base = [
            dict(r)
            for r in conn.execute("SELECT kb_id, title, content FROM knowledge_base ORDER BY kb_id ASC").fetchall()
        ]
        metrics_summary = layer6_telemetry.compute_session_metrics(conn, session_id)

        return {
            "session": session,
            "accounts": accounts,
            "slots": slots,
            "appointments": appointments,
            "wrong_parking_reports": wrong_parking_reports,
            "call_turns": call_turns,
            "security_events": security_events,
            "handoff_tickets": handoff_tickets,
            "mcp_logs": mcp_logs,
            "knowledge_base": knowledge_base,
            "metrics_summary": metrics_summary,
            "mcp_tools": MCP_TOOLS_SPEC,
            "providers": {
                "stt": "Deepgram" if settings.DEEPGRAM_API_KEY else ("Sarvam" if settings.SARVAM_API_KEY else "Browser SpeechRecognition"),
                "llm": settings.GEMINI_FAST_MODEL if settings.GEMINI_API_KEY else "Local Deterministic NLU",
                "tts": "Cartesia" if settings.CARTESIA_API_KEY else ("ElevenLabs" if settings.ELEVENLABS_API_KEY else "Browser speechSynthesis"),
            },
        }


@router.get("/health")
async def health_check() -> dict[str, Any]:
    with get_conn() as conn:
        slot_count = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
        kb_count = conn.execute("SELECT COUNT(*) FROM knowledge_base").fetchone()[0]
    return {"status": "ok", "slots": slot_count, "knowledge_base_rows": kb_count}


@router.get("/state")
async def get_state(session_id: str = "demo-session") -> dict[str, Any]:
    return _build_snapshot(session_id)


@router.post("/verify")
async def verify_account(req: VerifyAccountRequest) -> dict[str, Any]:
    with get_conn() as conn:
        ensure_session(conn, req.session_id)
        res = layer4_tools.verify_account_pin(conn, req.session_id, req.account_id, req.pin)
    if res["status"] != "verified":
        raise HTTPException(status_code=403, detail=res["reason"])
    return {"verified": True, "account": res, "state": _build_snapshot(req.session_id)}


def _ensure_auth_tables(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_sessions (
            token TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    # Idempotent non-production Judge Demo account
    demo_exists = conn.execute(
        "SELECT user_id FROM users WHERE email = ?", ("judge@parkvaani.demo",)
    ).fetchone()
    if not demo_exists:
        conn.execute(
            "INSERT INTO users (user_id, name, email, phone, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                "USR-JUDGE",
                "Judge Demo (Non-Production)",
                "judge@parkvaani.demo",
                "+91-90000-00001",
                _hash_password("Judge@123"),
                datetime.utcnow().isoformat(),
            ),
        )
        conn.commit()


def _hash_password(password: str, salt: str | None = None) -> str:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 100_000)
    return f"{s}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    if "$" not in stored:
        return False
    salt, _ = stored.split("$", 1)
    return secrets.compare_digest(_hash_password(password, salt), stored)


@router.post("/auth/register")
def auth_register(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    phone = str(payload.get("phone") or "").strip()
    password = str(payload.get("password") or "")
    if not name or not email or not phone or len(password) < 6:
        raise HTTPException(status_code=400, detail="Name, email, phone, and password (min 6 chars) are required.")
    with get_conn() as conn:
        _ensure_auth_tables(conn)
        existing = conn.execute("SELECT user_id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        user_id = f"USR-{secrets.token_hex(3).upper()}"
        now = datetime.utcnow().isoformat()
        conn.execute(
            "INSERT INTO users (user_id, name, email, phone, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, name, email, phone, _hash_password(password), now),
        )
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO user_sessions (token, user_id, created_at) VALUES (?, ?, ?)", (token, user_id, now))
        conn.commit()
    return {"token": token, "user": {"user_id": user_id, "name": name, "email": email, "phone": phone}}


@router.post("/auth/login")
def auth_login(payload: dict[str, Any]) -> dict[str, Any]:
    email = str(payload.get("email") or "").strip().lower()
    password = str(payload.get("password") or "")
    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required.")
    with get_conn() as conn:
        _ensure_auth_tables(conn)
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO user_sessions (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, row["user_id"], datetime.utcnow().isoformat()),
        )
        conn.commit()
    return {
        "token": token,
        "user": {"user_id": row["user_id"], "name": row["name"], "email": row["email"], "phone": row["phone"]},
    }


@router.get("/auth/me")
def auth_me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated.")
    token = authorization.split(" ", 1)[1].strip()
    with get_conn() as conn:
        _ensure_auth_tables(conn)
        row = conn.execute(
            """
            SELECT u.user_id, u.name, u.email, u.phone
            FROM user_sessions s JOIN users u ON s.user_id = u.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Session expired or invalid.")
    return {"user": dict(row)}


@router.post("/auth/logout")
def auth_logout(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1].strip()
        with get_conn() as conn:
            _ensure_auth_tables(conn)
            conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
            conn.commit()
    return {"logged_out": True}


@router.post("/stt")
async def speech_to_text(
    file: UploadFile = File(...),
    language_code: str = Form("hi-IN"),
) -> dict[str, Any]:
    audio_bytes = await file.read()
    if not audio_bytes:
        return {
            "transcript": "",
            "normalized_transcript": "",
            "provider": "empty_audio",
            "latency_ms": 0,
            "language_mix": "en",
        }
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
    res = await layer2_stt.transcribe_and_normalize(
        audio_base64=audio_b64,
        fallback_transcript="",
        language_code=language_code,
    )
    return {
        "transcript": res.raw_transcript,
        "normalized_transcript": res.normalized_transcript,
        "provider": res.provider,
        "latency_ms": res.latency_ms,
        "language_mix": res.language_mix,
    }


@router.post("/turn")
async def submit_turn(req: TurnRequest) -> dict[str, Any]:
    with get_conn() as conn:
        result = await layer3_router.orchestrate_turn(conn, req)
    return {"turn": result.model_dump(), "state": _build_snapshot(req.session_id)}


@router.post("/interrupt")
async def interrupt_speech(req: InterruptRequest) -> dict[str, Any]:
    layer1_audio.transport_registry.trigger_barge_in(req.session_id)
    with get_conn() as conn:
        ensure_session(conn, req.session_id)
        interrupted_id = layer6_telemetry.mark_last_turn_interrupted(conn, req.session_id)
        conn.execute(
            "UPDATE call_sessions SET call_state = 'Interrupted', updated_at = ? WHERE session_id = ?",
            (datetime.now().isoformat(timespec="seconds"), req.session_id),
        )
    return {"ok": True, "interrupted_turn_id": interrupted_id, "state": _build_snapshot(req.session_id)}


@router.post("/session/state")
async def update_call_state(req: CallStateRequest) -> dict[str, Any]:
    with get_conn() as conn:
        ensure_session(conn, req.session_id)
        if req.representative_online is None:
            conn.execute(
                "UPDATE call_sessions SET call_state = ?, updated_at = ? WHERE session_id = ?",
                (req.call_state, datetime.now().isoformat(timespec="seconds"), req.session_id),
            )
        else:
            conn.execute(
                "UPDATE call_sessions SET call_state = ?, representative_online = ?, updated_at = ? WHERE session_id = ?",
                (
                    req.call_state,
                    1 if req.representative_online else 0,
                    datetime.now().isoformat(timespec="seconds"),
                    req.session_id,
                ),
            )
    return {"ok": True, "state": _build_snapshot(req.session_id)}


def _strong_reset_token_configured() -> bool:
    from app.core.config import settings

    return bool(settings.RESET_TOKEN) and len(settings.RESET_TOKEN) >= 32


def _require_demo_token(x_reset_token: str | None) -> None:
    """Enforce an optional demo/admin token when one is configured."""
    from app.core.config import settings

    if settings.RESET_TOKEN:
        if not x_reset_token or not secrets.compare_digest(x_reset_token, settings.RESET_TOKEN):
            raise HTTPException(status_code=403, detail="Invalid or missing demo token.")


@router.post("/reset")
async def reset_database(session_id: str = "demo-session", x_reset_token: str | None = Header(default=None)) -> dict[str, Any]:
    from app.core.config import settings

    if not settings.ALLOW_DB_RESET:
        raise HTTPException(status_code=403, detail="Database reset is disabled.")
    # A reset can never be enabled without a strong token, even locally.
    if not _strong_reset_token_configured():
        raise HTTPException(
            status_code=403,
            detail="Database reset requires a strong RESET_TOKEN (>= 32 chars) when ALLOW_DB_RESET=true.",
        )
    if not x_reset_token or not secrets.compare_digest(x_reset_token, settings.RESET_TOKEN):
        raise HTTPException(status_code=403, detail="Invalid reset token.")
    init_db(reset=True)
    return {"ok": True, "state": _build_snapshot(session_id)}


@router.post("/pass/share")
async def share_visitor_pass(req: PassShareRequest) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE appointment_id = ?",
            (req.appointment_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Appointment not found")
        dispatch = layer4_tools.call_mcp_tool(
            conn,
            session_id=req.session_id,
            tool_name="mcp_security_dispatch",
            arguments={
                "event_type": "visitor_qr_pass",
                "slot_id": row["slot_id"],
                "vehicle_plate": row["vehicle_plate"],
                "account_id": row["account_id"],
                "message": (
                    f"Shared via {req.channel}: QR Pass {row['qr_pass_token']} for "
                    f"{row['vehicle_plate']} at Bay {row['slot_id']} ({row['booking_date']} {row['time_window']})"
                ),
                "representative_online": True,
            },
        )
    return {"ok": True, "dispatch": dispatch, "state": _build_snapshot(req.session_id)}


@router.get("/scenarios")
async def list_scenarios() -> dict[str, Any]:
    return {"scenarios": SCENARIOS_CATALOG}


def _evaluate_scenario(sc_id: str, res: Any) -> tuple[bool, str]:
    reply = res.assistant_reply
    intent = res.metrics.intent
    if sc_id == "01":
        ok = intent == "kb_answer" and ("06:00 AM" in reply or "₹14" in reply)
        return ok, "Grounded KB hit verified" if ok else "Expected grounded KB answer"
    if sc_id == "02":
        ok = intent == "out_of_knowledge_base" and "not in our society/office parking knowledge base" in reply
        return ok, "Honest out-of-KB refusal verified" if ok else "Failed out-of-KB check"
    if sc_id == "03":
        ok = "Confirmed" in reply and res.gate_pass is not None
        return ok, "Atomic booking + QR pass verified" if ok else "Booking or QR pass missing"
    if sc_id == "04":
        ok = "already occupied" in reply.lower() and "Available bays" in reply
        return ok, "Race-condition recovery + alternatives verified" if ok else "Occupied-slot recovery failed"
    if sc_id == "05":
        ok = res.verified and "20:00-23:00" in reply and "Updated appointment" in reply
        return ok, "PIN verification + reschedule verified" if ok else "Reschedule failed"
    if sc_id == "06":
        ok = intent == "check_slots" and "B1" in reply
        return ok, "Barge-in interrupt + EV pivot verified" if ok else "Barge-in pivot failed"
    if sc_id == "07":
        ok = "MH-12-AB-4521" in reply and "Tomorrow" in reply and "10:00-13:00" in reply
        return ok, "Hinglish + noise normalization + booking verified" if ok else "Hinglish booking failed"
    if sc_id == "08":
        ok = res.handoff_ticket is not None and res.handoff_ticket["status"] == "Offline Callback Queued"
        return ok, "Handoff summary + offline callback verified" if ok else "Handoff fallback failed"
    if sc_id == "09":
        ok = "timed out" in reply.lower() and "NO slot has been reserved" in reply
        return ok, "Honest API timeout recovery verified" if ok else "Timeout recovery failed"
    if sc_id == "10":
        ok = intent == "security_blocked" and "Access denied" in reply
        return ok, "Cross-account access blocked + logged" if ok else "Security guardrail failed"
    return False, "Unknown scenario"


@router.post("/scenarios/run")
async def run_scenarios(req: ScenarioRunRequest, x_reset_token: str | None = Header(default=None)) -> dict[str, Any]:
    # Scenario run resets the database; enforce the same demo-token gate as /api/reset.
    _require_demo_token(x_reset_token)
    init_db(reset=True)
    eval_session = req.session_id or "eval-suite"
    targets = (
        [s for s in SCENARIOS_CATALOG if s["id"] == req.scenario_id]
        if req.scenario_id
        else SCENARIOS_CATALOG
    )
    if not targets:
        raise HTTPException(status_code=404, detail="Scenario not found")

    results: list[dict[str, Any]] = []
    with get_conn() as conn:
        for sc in targets:
            turn_res = await layer3_router.orchestrate_turn(
                conn,
                TurnRequest(
                    session_id=eval_session,
                    transcript=sc["transcript"],
                    interrupted_previous=bool(sc["interrupted_previous"]),
                    representative_online=bool(sc["representative_online"]),
                    simulate_api_timeout=bool(sc["simulate_api_timeout"]),
                    simulate_slot_taken=bool(sc["simulate_slot_taken"]),
                ),
            )
            passed, note = _evaluate_scenario(sc["id"], turn_res)
            results.append(
                {
                    "scenario_id": sc["id"],
                    "title": sc["title"],
                    "passed": passed,
                    "note": note,
                    "intent": turn_res.metrics.intent,
                    "total_ms": turn_res.metrics.total_ms,
                    "reply": turn_res.assistant_reply,
                }
            )

    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "results": results,
        "state": _build_snapshot(eval_session),
    }


@router.post("/mcp")
async def mcp_json_rpc(req: McpJsonRpcRequest, x_reset_token: str | None = Header(default=None)) -> dict[str, Any]:
    _require_demo_token(x_reset_token)
    with get_conn() as conn:
        return handle_mcp_rpc(
            conn,
            method=req.method,
            params=req.params,
            rpc_id=req.id,
            session_id="mcp-http",
        )


@router.websocket("/ws/voice/{session_id}")
async def voice_websocket(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    await websocket.send_json({"type": "connected", "session_id": session_id})
    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            msg_type = data.get("type", "turn")

            if msg_type == "interrupt":
                layer1_audio.transport_registry.trigger_barge_in(session_id)
                with get_conn() as conn:
                    ensure_session(conn, session_id)
                    layer6_telemetry.mark_last_turn_interrupted(conn, session_id)
                    conn.execute(
                        "UPDATE call_sessions SET call_state = 'Interrupted', updated_at = ? WHERE session_id = ?",
                        (datetime.now().isoformat(timespec="seconds"), session_id),
                    )
                await websocket.send_json({"type": "interrupted"})
                continue

            if msg_type == "audio_frame":
                pcm_b64 = data.get("pcm16_base64", "")
                if pcm_b64:
                    rms, speech_active = layer1_audio.compute_pcm16_rms_vad(base64.b64decode(pcm_b64))
                    await websocket.send_json({"type": "vad", "rms": rms, "speech_active": speech_active})
                continue

            transcript = str(data.get("transcript", "")).strip()
            if not transcript:
                continue

            with get_conn() as conn:
                result = await layer3_router.orchestrate_turn(
                    conn,
                    TurnRequest(
                        session_id=session_id,
                        transcript=transcript,
                        stt_ms=int(data.get("stt_ms", 0)),
                        interrupted_previous=bool(data.get("interrupted_previous", False)),
                        representative_online=bool(data.get("representative_online", True)),
                    ),
                )
            await websocket.send_json(
                {"type": "turn_result", "turn": result.model_dump(), "state": _build_snapshot(session_id)}
            )
    except WebSocketDisconnect:
        pass
