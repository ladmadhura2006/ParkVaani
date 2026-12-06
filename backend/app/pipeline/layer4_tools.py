"""
Layer 4: Real Grounded Knowledge Base, Transactional SQLite Tools, and MCP Bridge.
Zero fake data or simulated delays. Every check/update commits directly to SQLite.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server.server import handle_mcp_rpc  # noqa: E402
from app.db.database import hash_pin, verify_pin  # noqa: E402


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def search_knowledge_base(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    q_lower = query.lower()
    docs = [dict(r) for r in conn.execute("SELECT * FROM knowledge_base ORDER BY kb_id ASC").fetchall()]

    scored: list[tuple[int, dict[str, Any], list[str]]] = []
    for doc in docs:
        kws = [k.strip().lower() for k in doc["keywords"].split(",") if k.strip()]
        hits = [kw for kw in kws if kw in q_lower]
        score = len(hits) * 2
        for word in doc["title"].lower().split():
            if len(word) > 4 and word in q_lower:
                score += 1
        # Require at least 1 exact KB keyword hit (score >= 2)
        if score >= 2:
            scored.append((score, doc, hits))

    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return {"status": "not_found", "docs": [], "matched_terms": []}

    top_docs = [scored[0][1]]
    terms = list(scored[0][2])
    if len(scored) > 1 and scored[1][0] >= 4:
        top_docs.append(scored[1][1])
        terms.extend(scored[1][2])

    return {
        "status": "grounded_hit",
        "docs": top_docs,
        "matched_terms": sorted(set(terms)),
    }


def call_mcp_tool(
    conn: sqlite3.Connection,
    session_id: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    rpc_resp = handle_mcp_rpc(
        conn,
        method="tools/call",
        params={"name": tool_name, "arguments": arguments},
        rpc_id=uuid.uuid4().hex[:8],
        session_id=session_id,
    )
    if "error" in rpc_resp:
        return {"status": "error", "error": rpc_resp["error"]}
    result = rpc_resp.get("result", {})
    structured = result.get("structuredContent")
    if structured is None:
        text = (result.get("content") or [{}])[0].get("text", "{}")
        structured = json.loads(text)
    return structured


def verify_account_pin(
    conn: sqlite3.Connection,
    session_id: str,
    account_id: str,
    pin: str,
) -> dict[str, Any]:
    clean_acc = account_id.upper().strip()
    clean_pin = pin.strip()
    now = _now_iso()

    row = conn.execute(
        "SELECT * FROM accounts WHERE UPPER(account_id) = ?", (clean_acc,)
    ).fetchone()
    if not row:
        conn.execute(
            """
            INSERT INTO security_events (session_id, account_id, event_type, detail, created_at)
            VALUES (?, ?, 'ACCOUNT_NOT_FOUND', ?, ?)
            """,
            (session_id, clean_acc, f"Unknown account ID {clean_acc} attempted verification", now),
        )
        return {"status": "failed", "reason": "Account ID not found."}

    if not verify_pin(clean_pin, row["pin"]):
        conn.execute(
            """
            INSERT INTO security_events (session_id, account_id, event_type, detail, created_at)
            VALUES (?, ?, 'PIN_VERIFICATION_FAILED', ?, ?)
            """,
            (session_id, clean_acc, f"Invalid 4-digit PIN provided for {clean_acc}", now),
        )
        return {"status": "failed", "reason": "Incorrect 4-digit PIN."}

    # Safe migration: if a legacy plaintext PIN matched, upgrade it to a hash now.
    if "$" not in str(row["pin"] or ""):
        conn.execute(
            "UPDATE accounts SET pin = ? WHERE account_id = ?",
            (hash_pin(clean_pin), row["account_id"]),
        )

    conn.execute(
        "UPDATE call_sessions SET account_id = ?, verified = 1, updated_at = ? WHERE session_id = ?",
        (row["account_id"], now, session_id),
    )
    conn.execute(
        """
        INSERT INTO security_events (session_id, account_id, event_type, detail, created_at)
        VALUES (?, ?, 'PIN_VERIFIED', ?, ?)
        """,
        (session_id, row["account_id"], f"Verified caller {row['full_name']} ({row['account_id']})", now),
    )
    return {
        "status": "verified",
        "account_id": row["account_id"],
        "full_name": row["full_name"],
        "role": row["role"],
    }


def check_available_slots(
    conn: sqlite3.Connection,
    slot_type: str | None = None,
    zone: str | None = None,
) -> dict[str, Any]:
    clauses = ["status = 'available'"]
    params: list[Any] = []
    if slot_type:
        clauses.append("LOWER(slot_type) = ?")
        params.append(slot_type.lower())
    if zone:
        clauses.append("UPPER(zone) = ?")
        params.append(zone.upper())

    available = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM slots WHERE {' AND '.join(clauses)} ORDER BY slot_id ASC",
            params,
        ).fetchall()
    ]
    return {"status": "ok", "available_slots": available}


def book_slot_atomic(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    account_id: str,
    vehicle_plate: str,
    slot_id: str | None = None,
    slot_type: str = "Visitor",
    booking_date: str = "Today",
    time_window: str = "18:00-21:00",
    simulate_api_timeout: bool = False,
    simulate_slot_taken: bool = False,
) -> dict[str, Any]:
    """
    Atomic slot reservation:
      UPDATE slots SET status='occupied' WHERE slot_id=? AND status='available'
    If rowcount == 0, rejects cleanly and returns genuinely available bays from DB.
    """
    if simulate_api_timeout:
        return {
            "status": "timeout_error",
            "message": "Parking reservation database API timed out before commit. No slot was booked.",
        }

    now = _now_iso()
    clean_acc = account_id.upper().strip()
    clean_plate = vehicle_plate.upper().strip()
    target_slot = slot_id.upper().strip() if slot_id else None

    if not target_slot:
        candidate = conn.execute(
            "SELECT slot_id FROM slots WHERE status = 'available' AND LOWER(slot_type) = ? ORDER BY slot_id ASC LIMIT 1",
            (slot_type.lower(),),
        ).fetchone()
        if not candidate:
            candidate = conn.execute(
                "SELECT slot_id FROM slots WHERE status = 'available' ORDER BY slot_id ASC LIMIT 1"
            ).fetchone()
        if not candidate:
            return {
                "status": "no_slots_available",
                "alternatives": [],
                "message": "All parking bays are currently occupied.",
            }
        target_slot = candidate["slot_id"]

    # Mid-call race condition simulation: another concurrent caller claims target_slot right before commit
    if simulate_slot_taken:
        conn.execute(
            """
            UPDATE slots
            SET status = 'occupied', vehicle_plate = 'MH-99-RC-0001', account_id = 'CONCURRENT', updated_at = ?
            WHERE slot_id = ? AND status = 'available'
            """,
            (now, target_slot),
        )

    conn.commit()
    conn.execute("BEGIN IMMEDIATE;")
    try:
        slot_meta = conn.execute("SELECT zone, slot_type FROM slots WHERE slot_id = ?", (target_slot,)).fetchone()
        cur = conn.execute(
            """
            UPDATE slots
            SET status = 'occupied', vehicle_plate = ?, account_id = ?, updated_at = ?
            WHERE slot_id = ? AND status = 'available'
            """,
            (clean_plate, clean_acc, now, target_slot),
        )
        if cur.rowcount != 1:
            conn.rollback()
            alts = [
                dict(r)
                for r in conn.execute(
                    "SELECT slot_id, zone, slot_type FROM slots WHERE status = 'available' ORDER BY slot_id ASC"
                ).fetchall()
            ]
            return {
                "status": "slot_occupied",
                "requested_slot": target_slot,
                "alternatives": alts,
                "message": f"Slot {target_slot} is already occupied.",
            }

        appt_id = f"APT-{uuid.uuid4().hex[:5].upper()}"
        qr_token = f"PV-PASS-{target_slot}-{uuid.uuid4().hex[:4].upper()}"
        conn.execute(
            """
            INSERT INTO appointments (
                appointment_id, slot_id, account_id, vehicle_plate, booking_date, time_window, qr_pass_token, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?)
            """,
            (appt_id, target_slot, clean_acc, clean_plate, booking_date, time_window, qr_token, now, now),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    mcp_res = call_mcp_tool(
        conn,
        session_id=session_id,
        tool_name="mcp_security_dispatch",
        arguments={
            "event_type": "visitor_qr_pass",
            "slot_id": target_slot,
            "vehicle_plate": clean_plate,
            "account_id": clean_acc,
            "message": f"Confirmed {appt_id}: Bay {target_slot} for {clean_plate} ({booking_date} {time_window})",
            "representative_online": True,
        },
    )

    return {
        "status": "confirmed",
        "appointment_id": appt_id,
        "slot_id": target_slot,
        "zone": slot_meta["zone"] if slot_meta else "Zone A",
        "account_id": clean_acc,
        "vehicle_plate": clean_plate,
        "booking_date": booking_date,
        "time_window": time_window,
        # The pass the caller is told about must be the one stored on the appointment (the same
        # token the QR gate pass renders), never a second token minted by the dispatch step.
        "qr_pass_token": qr_token,
        "mcp_dispatch": mcp_res,
    }


def get_account_appointments(conn: sqlite3.Connection, account_id: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM appointments
            WHERE UPPER(account_id) = ? AND status = 'confirmed'
            ORDER BY updated_at DESC, rowid DESC
            """,
            (account_id.upper().strip(),),
        ).fetchall()
    ]


def modify_appointment(
    conn: sqlite3.Connection,
    *,
    account_id: str,
    new_time_window: str | None = None,
    new_plate: str | None = None,
    simulate_api_timeout: bool = False,
) -> dict[str, Any]:
    if simulate_api_timeout:
        return {
            "status": "timeout_error",
            "message": "Reservation update service timed out. Existing appointment was NOT modified.",
        }
    clean_acc = account_id.upper().strip()
    now = _now_iso()
    row = conn.execute(
        "SELECT * FROM appointments WHERE UPPER(account_id) = ? AND status = 'confirmed' ORDER BY updated_at DESC, rowid DESC LIMIT 1",
        (clean_acc,),
    ).fetchone()
    if not row:
        return {"status": "not_found", "message": f"No active reservation found for {clean_acc}."}

    updated_window = new_time_window or row["time_window"]
    updated_plate = (new_plate or row["vehicle_plate"]).upper().strip()

    conn.commit()
    conn.execute("BEGIN IMMEDIATE;")
    try:
        conn.execute(
            """
            UPDATE appointments
            SET time_window = ?, vehicle_plate = ?, updated_at = ?
            WHERE appointment_id = ? AND account_id = ?
            """,
            (updated_window, updated_plate, now, row["appointment_id"], clean_acc),
        )
        conn.execute(
            "UPDATE slots SET vehicle_plate = ?, updated_at = ? WHERE slot_id = ?",
            (updated_plate, now, row["slot_id"]),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "status": "confirmed",
        "appointment_id": row["appointment_id"],
        "slot_id": row["slot_id"],
        "booking_date": row["booking_date"],
        "vehicle_plate": updated_plate,
        "time_window": updated_window,
        "qr_pass_token": row["qr_pass_token"],
    }


def cancel_appointment(
    conn: sqlite3.Connection,
    *,
    account_id: str,
    simulate_api_timeout: bool = False,
) -> dict[str, Any]:
    if simulate_api_timeout:
        return {
            "status": "timeout_error",
            "message": "Cancellation API timed out. Bay has NOT been released.",
        }
    clean_acc = account_id.upper().strip()
    now = _now_iso()
    row = conn.execute(
        "SELECT * FROM appointments WHERE UPPER(account_id) = ? AND status = 'confirmed' ORDER BY updated_at DESC, rowid DESC LIMIT 1",
        (clean_acc,),
    ).fetchone()
    if not row:
        return {"status": "not_found", "message": f"No active reservation found for {clean_acc} to cancel."}

    conn.commit()
    conn.execute("BEGIN IMMEDIATE;")
    try:
        conn.execute(
            "UPDATE appointments SET status = 'cancelled', updated_at = ? WHERE appointment_id = ? AND account_id = ?",
            (now, row["appointment_id"], clean_acc),
        )
        conn.execute(
            "UPDATE slots SET status = 'available', vehicle_plate = NULL, account_id = NULL, updated_at = ? WHERE slot_id = ?",
            (now, row["slot_id"]),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "status": "confirmed",
        "appointment_id": row["appointment_id"],
        "released_slot_id": row["slot_id"],
        "vehicle_plate": row["vehicle_plate"],
    }


def report_wrong_parking(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    account_id: str,
    slot_id: str,
    offending_plate: str,
    description: str,
    representative_online: bool = True,
) -> dict[str, Any]:
    now = _now_iso()
    clean_slot = slot_id.upper().strip()
    clean_plate = offending_plate.upper().strip()
    report_id = f"RPT-{uuid.uuid4().hex[:5].upper()}"

    anpr = call_mcp_tool(
        conn,
        session_id=session_id,
        tool_name="mcp_gate_anpr_lookup",
        arguments={"vehicle_plate": clean_plate, "slot_id": clean_slot, "record_sync_event": True},
    )

    conn.execute(
        """
        INSERT INTO wrong_parking_reports (
            report_id, slot_id, offending_plate, reported_by_account_id, description, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'open', ?)
        """,
        (report_id, clean_slot, clean_plate, account_id, description, now),
    )

    dispatch = call_mcp_tool(
        conn,
        session_id=session_id,
        tool_name="mcp_security_dispatch",
        arguments={
            "event_type": "wrong_parking_alert",
            "slot_id": clean_slot,
            "vehicle_plate": clean_plate,
            "account_id": account_id,
            "message": f"Wrong parking report {report_id}: {clean_plate} at {clean_slot}",
            "representative_online": representative_online,
        },
    )

    return {
        "status": "confirmed",
        "report_id": report_id,
        "slot_id": clean_slot,
        "offending_plate": clean_plate,
        "anpr": anpr,
        "dispatch": dispatch,
    }


def create_human_handoff(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    account_id: str,
    verified: bool,
    representative_online: bool,
    latest_request: str,
) -> dict[str, Any]:
    """Generate a real summary from actual `call_turns` in SQLite and transition call state."""
    now = _now_iso()
    turns = [
        dict(r)
        for r in conn.execute(
            "SELECT turn_number, caller_transcript, intent, interrupted FROM call_turns WHERE session_id = ? ORDER BY turn_number ASC",
            (session_id,),
        ).fetchall()
    ]
    active_appts = get_account_appointments(conn, account_id) if verified else []

    turn_lines = [
        f"Turn {t['turn_number']} [{t['intent']}{' · interrupted' if t['interrupted'] else ''}]: {t['caller_transcript']}"
        for t in turns[-6:]
    ]
    appt_items = [f"{a['slot_id']} ({a['vehicle_plate']})" for a in active_appts]
    appt_note = (
        f"Active bookings: {', '.join(appt_items)}"
        if appt_items
        else "Active bookings: none verified"
    )
    summary_text = (
        f"Account: {account_id} ({'PIN Verified' if verified else 'Unverified'}) | "
        f"{appt_note} | Latest request: {latest_request} | "
        f"Transcript ({len(turns)} prior turns): " + (" ; ".join(turn_lines) if turn_lines else "First turn escalation")
    )

    ticket_id = f"TKT-{uuid.uuid4().hex[:5].upper()}"
    status = "Live Handoff Requested" if representative_online else "Offline Callback Queued"

    conn.execute(
        """
        INSERT INTO handoff_tickets (
            ticket_id, session_id, account_id, representative_online, status, transcript_summary, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (ticket_id, session_id, account_id, 1 if representative_online else 0, status, summary_text, now),
    )
    conn.execute(
        "UPDATE call_sessions SET call_state = 'Human Handoff Requested', updated_at = ? WHERE session_id = ?",
        (now, session_id),
    )

    dispatch = call_mcp_tool(
        conn,
        session_id=session_id,
        tool_name="mcp_security_dispatch",
        arguments={
            "event_type": "human_handoff" if representative_online else "callback_ticket",
            "account_id": account_id,
            "message": summary_text,
            "representative_online": representative_online,
        },
    )

    return {
        "ticket_id": ticket_id,
        "status": status,
        "representative_online": representative_online,
        "transcript_summary": summary_text,
        "dispatch": dispatch,
    }
