import json
import sqlite3
from datetime import datetime
from typing import Any
from uuid import uuid4

import httpx

from app.core.config import settings
from app.schemas.sahayak import ToolTrace

SERVICE_LABELS = {
    "lab_visit": "Home Lab Blood Test",
    "bp_checkup": "BP & Vitals Checkup",
    "doctor_checkup": "Doctor Checkup",
    "caregiver_visit": "Caregiver Home Visit",
    "pharmacy_refill": "Pharmacy Refill Delivery",
}


def check_slots(
    conn: sqlite3.Connection,
    service_type: str | None = None,
    fasting_required: bool = False,
    date_filter: str | None = None,
) -> tuple[list[dict[str, Any]], ToolTrace]:
    query = "SELECT * FROM slots WHERE is_booked = 0"
    params: list[Any] = []

    if service_type and service_type in SERVICE_LABELS:
        query += " AND service_type = ?"
        params.append(service_type)
    if date_filter:
        query += " AND slot_date = ?"
        params.append(date_filter)

    if fasting_required:
        query += " ORDER BY is_fasting_friendly DESC, slot_date ASC, id ASC"
    else:
        query += " ORDER BY slot_date ASC, id ASC"

    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    trace = ToolTrace(
        tool_name="check_slots",
        arguments={
            "service_type": service_type or "all",
            "fasting_required": fasting_required,
            "date": date_filter or "upcoming",
        },
        status="ok",
        result_summary=f"Found {len(rows)} available slot(s)"
        + (" (early morning fasting prioritized)" if fasting_required else ""),
    )
    return rows, trace


def send_family_approval(
    conn: sqlite3.Connection,
    booking_id: str,
    action_type: str,
    summary_text: str,
) -> tuple[dict[str, Any], ToolTrace]:
    now_iso = datetime.now().isoformat(timespec="seconds")
    notif_id = f"WA-{uuid4().hex[:6].upper()}"
    delivery_channel = "simulated"

    # Optional Twilio WhatsApp dispatch
    if settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_WHATSAPP_FROM and settings.FAMILY_WHATSAPP_TO:
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"
            with httpx.Client(timeout=3.0) as client:
                resp = client.post(
                    url,
                    auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
                    data={
                        "From": settings.TWILIO_WHATSAPP_FROM,
                        "To": settings.FAMILY_WHATSAPP_TO,
                        "Body": summary_text,
                    },
                )
                if 200 <= resp.status_code < 300:
                    delivery_channel = "twilio_whatsapp"
        except Exception:
            delivery_channel = "simulated"

    # Optional Webhook dispatch
    elif settings.FAMILY_WEBHOOK_URL:
        try:
            with httpx.Client(timeout=2.5) as client:
                resp = client.post(
                    settings.FAMILY_WEBHOOK_URL,
                    json={
                        "notification_id": notif_id,
                        "booking_id": booking_id,
                        "action_type": action_type,
                        "message": summary_text,
                    },
                )
                if 200 <= resp.status_code < 300:
                    delivery_channel = "webhook"
        except Exception:
            delivery_channel = "simulated"

    approval_status = "canceled" if action_type == "CANCELED" else "pending"

    conn.execute(
        """
        INSERT INTO whatsapp_notifications (
            id, booking_id, recipient_name, recipient_phone, action_type,
            message_text, approval_status, delivery_channel, family_note, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
        """,
        (
            notif_id,
            booking_id,
            settings.DEFAULT_CAREGIVER_NAME,
            settings.DEFAULT_CALLER_ID,
            action_type,
            summary_text,
            approval_status,
            delivery_channel,
            now_iso,
            now_iso,
        ),
    )

    notif_row = dict(
        conn.execute(
            "SELECT * FROM whatsapp_notifications WHERE id = ?", (notif_id,)
        ).fetchone()
    )

    trace = ToolTrace(
        tool_name="send_family_approval",
        arguments={"booking_id": booking_id, "action_type": action_type},
        status="ok",
        result_summary=f"WhatsApp card {notif_id} dispatched ({delivery_channel})",
    )
    return notif_row, trace


def book_appointment(
    conn: sqlite3.Connection,
    slot_id: str,
    patient_name: str | None = None,
    fasting_required: bool = False,
    fasting_confirmed: bool = False,
    notes: str = "",
) -> tuple[dict[str, Any] | None, list[ToolTrace], str | None]:
    traces: list[ToolTrace] = []
    slot = conn.execute("SELECT * FROM slots WHERE id = ?", (slot_id,)).fetchone()
    if slot is None:
        traces.append(
            ToolTrace(
                tool_name="book_appointment",
                arguments={"slot_id": slot_id},
                status="blocked",
                result_summary=f"Rejected unknown slot_id '{slot_id}'",
            )
        )
        return None, traces, f"Slot '{slot_id}' does not exist in our verified schedule."

    # Atomic conditional update prevents double-booking race conditions
    cursor = conn.execute(
        "UPDATE slots SET is_booked = 1 WHERE id = ? AND is_booked = 0",
        (slot_id,),
    )
    if cursor.rowcount == 0:
        traces.append(
            ToolTrace(
                tool_name="book_appointment",
                arguments={"slot_id": slot_id},
                status="blocked",
                result_summary=f"Slot '{slot_id}' is already booked (double-booking prevented)",
            )
        )
        return None, traces, f"The {slot['slot_time']} slot is already booked. Let's pick another open time."

    booking_id = f"BK-{uuid4().hex[:4].upper()}"
    now_iso = datetime.now().isoformat(timespec="seconds")
    patient = patient_name or settings.DEFAULT_PATIENT_NAME

    conn.execute(
        """
        INSERT INTO bookings (
            id, slot_id, patient_name, service_type, provider_name,
            slot_date, slot_time, fasting_required, fasting_confirmed,
            notes, status, family_status, family_note, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', 'pending', '', ?, ?)
        """,
        (
            booking_id,
            slot["id"],
            patient,
            slot["service_type"],
            slot["provider_name"],
            slot["slot_date"],
            slot["slot_time"],
            1 if fasting_required else 0,
            1 if fasting_confirmed else 0,
            notes,
            now_iso,
            now_iso,
        ),
    )

    service_label = SERVICE_LABELS.get(slot["service_type"], slot["service_type"])
    traces.append(
        ToolTrace(
            tool_name="book_appointment",
            arguments={"slot_id": slot_id, "fasting_required": fasting_required},
            status="ok",
            result_summary=f"Booked {booking_id} ({service_label} at {slot['slot_time']})",
        )
    )

    fasting_note = " Fasting required (8-10h)." if fasting_required else ""
    wa_msg = (
        f"Namaste Priya! Sahayak booked {service_label} for {patient} "
        f"with {slot['provider_name']} on {slot['slot_date']} at {slot['slot_time']} "
        f"({slot['visit_mode']}, Rs.{slot['price_inr']}).{fasting_note} Please Approve or Request Change."
    )
    _, wa_trace = send_family_approval(conn, booking_id, "BOOKED", wa_msg)
    traces.append(wa_trace)

    booking = dict(
        conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    )
    return booking, traces, None


def reschedule_appointment(
    conn: sqlite3.Connection,
    booking_id: str,
    new_slot_id: str,
    pin_verified: bool,
) -> tuple[dict[str, Any] | None, list[ToolTrace], str | None]:
    traces: list[ToolTrace] = []
    if not pin_verified:
        traces.append(
            ToolTrace(
                tool_name="reschedule_appointment",
                arguments={"booking_id": booking_id, "new_slot_id": new_slot_id},
                status="blocked",
                result_summary="Blocked: 4-digit PIN verification required before rescheduling",
            )
        )
        return None, traces, "PIN_REQUIRED"

    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = ? AND status != 'canceled'", (booking_id,)
    ).fetchone()
    if booking is None:
        traces.append(
            ToolTrace(
                tool_name="reschedule_appointment",
                arguments={"booking_id": booking_id, "new_slot_id": new_slot_id},
                status="error",
                result_summary=f"Active booking '{booking_id}' not found",
            )
        )
        return None, traces, f"No active booking found with ID {booking_id}."

    new_slot = conn.execute("SELECT * FROM slots WHERE id = ?", (new_slot_id,)).fetchone()
    if new_slot is None:
        traces.append(
            ToolTrace(
                tool_name="reschedule_appointment",
                arguments={"booking_id": booking_id, "new_slot_id": new_slot_id},
                status="blocked",
                result_summary=f"Rejected unknown new_slot_id '{new_slot_id}'",
            )
        )
        return None, traces, f"Requested slot '{new_slot_id}' does not exist."

    if new_slot["id"] == booking["slot_id"]:
        return dict(booking), traces, "Your appointment is already scheduled for that exact slot."

    # Reserve new slot atomically first
    cursor = conn.execute(
        "UPDATE slots SET is_booked = 1 WHERE id = ? AND is_booked = 0",
        (new_slot_id,),
    )
    if cursor.rowcount == 0:
        traces.append(
            ToolTrace(
                tool_name="reschedule_appointment",
                arguments={"booking_id": booking_id, "new_slot_id": new_slot_id},
                status="blocked",
                result_summary=f"New slot '{new_slot_id}' already booked",
            )
        )
        return None, traces, f"The {new_slot['slot_time']} slot is already taken. Let's pick another available slot."

    # Release old slot
    conn.execute("UPDATE slots SET is_booked = 0 WHERE id = ?", (booking["slot_id"],))

    now_iso = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        UPDATE bookings
        SET slot_id = ?, service_type = ?, provider_name = ?, slot_date = ?, slot_time = ?,
            status = 'rescheduled', family_status = 'pending', family_note = '', updated_at = ?
        WHERE id = ?
        """,
        (
            new_slot["id"],
            new_slot["service_type"],
            new_slot["provider_name"],
            new_slot["slot_date"],
            new_slot["slot_time"],
            now_iso,
            booking_id,
        ),
    )

    service_label = SERVICE_LABELS.get(new_slot["service_type"], new_slot["service_type"])
    traces.append(
        ToolTrace(
            tool_name="reschedule_appointment",
            arguments={"booking_id": booking_id, "new_slot_id": new_slot_id},
            status="ok",
            result_summary=f"Moved {booking_id} from {booking['slot_time']} to {new_slot['slot_time']}",
        )
    )

    wa_msg = (
        f"Update for Priya: {booking['patient_name']}'s {service_label} ({booking_id}) "
        f"was rescheduled from {booking['slot_time']} to {new_slot['slot_date']} at {new_slot['slot_time']}. "
        f"Please Approve or Request Change."
    )
    _, wa_trace = send_family_approval(conn, booking_id, "RESCHEDULED", wa_msg)
    traces.append(wa_trace)

    updated = dict(conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone())
    return updated, traces, None


def cancel_appointment(
    conn: sqlite3.Connection,
    booking_id: str,
    pin_verified: bool,
    reason: str = "Requested by patient",
) -> tuple[dict[str, Any] | None, list[ToolTrace], str | None]:
    traces: list[ToolTrace] = []
    if not pin_verified:
        traces.append(
            ToolTrace(
                tool_name="cancel_appointment",
                arguments={"booking_id": booking_id},
                status="blocked",
                result_summary="Blocked: 4-digit PIN verification required before canceling",
            )
        )
        return None, traces, "PIN_REQUIRED"

    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = ? AND status != 'canceled'", (booking_id,)
    ).fetchone()
    if booking is None:
        traces.append(
            ToolTrace(
                tool_name="cancel_appointment",
                arguments={"booking_id": booking_id},
                status="error",
                result_summary=f"Active booking '{booking_id}' not found",
            )
        )
        return None, traces, f"No active booking found with ID {booking_id}."

    conn.execute("UPDATE slots SET is_booked = 0 WHERE id = ?", (booking["slot_id"],))
    now_iso = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        UPDATE bookings
        SET status = 'canceled', family_status = 'canceled', family_note = ?, updated_at = ?
        WHERE id = ?
        """,
        (reason, now_iso, booking_id),
    )

    service_label = SERVICE_LABELS.get(booking["service_type"], booking["service_type"])
    traces.append(
        ToolTrace(
            tool_name="cancel_appointment",
            arguments={"booking_id": booking_id, "reason": reason},
            status="ok",
            result_summary=f"Canceled {booking_id} and released slot {booking['slot_id']}",
        )
    )

    wa_msg = (
        f"Alert for Priya: {booking['patient_name']}'s {service_label} ({booking_id}) "
        f"for {booking['slot_date']} at {booking['slot_time']} has been canceled ({reason})."
    )
    _, wa_trace = send_family_approval(conn, booking_id, "CANCELED", wa_msg)
    traces.append(wa_trace)

    updated = dict(conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone())
    return updated, traces, None


def escalate_to_human(
    conn: sqlite3.Connection,
    session_id: str,
    reason: str,
    human_available: bool = True,
) -> tuple[dict[str, Any], list[ToolTrace]]:
    now_iso = datetime.now().isoformat(timespec="seconds")
    handoff_id = f"HO-{uuid4().hex[:5].upper()}"
    recent_turns = conn.execute(
        "SELECT user_transcript, assistant_reply FROM telemetry_logs WHERE session_id = ? ORDER BY turn_number DESC LIMIT 3",
        (session_id,),
    ).fetchall()
    active_bookings = conn.execute(
        "SELECT id, service_type, slot_date, slot_time, status FROM bookings WHERE status != 'canceled' ORDER BY updated_at DESC LIMIT 2"
    ).fetchall()

    turns_summary = " | ".join(r["user_transcript"] for r in reversed(recent_turns)) or reason
    bk_summary = ", ".join(f"{b['id']} ({b['slot_time']})" for b in active_bookings) or "None"
    summary_text = (
        f"Patient: {settings.DEFAULT_PATIENT_NAME} | Reason: {reason} | "
        f"Active Bookings: {bk_summary} | Recent Context: {turns_summary[:180]}"
    )

    status = "transferred_to_agent" if human_available else "callback_queued"
    conn.execute(
        """
        INSERT INTO handoff_logs (id, session_id, reason, human_available, summary_text, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            handoff_id,
            session_id,
            reason,
            1 if human_available else 0,
            summary_text,
            status,
            now_iso,
        ),
    )

    traces = [
        ToolTrace(
            tool_name="escalate_to_human",
            arguments={"reason": reason, "human_available": human_available},
            status="ok",
            result_summary=(
                f"Handoff {handoff_id}: live care coordinator connected with summary"
                if human_available
                else f"Handoff {handoff_id}: human desk busy, priority 15-min callback queued + family alerted"
            ),
        )
    ]

    if not human_available:
        _, wa_trace = send_family_approval(
            conn,
            active_bookings[0]["id"] if active_bookings else "BK-101",
            "HUMAN_CALLBACK",
            f"Sahayak Care Alert: {settings.DEFAULT_PATIENT_NAME} requested a human care coordinator ({reason}). All agents were busy, so a priority 15-minute callback is queued.",
        )
        traces.append(wa_trace)

    row = dict(conn.execute("SELECT * FROM handoff_logs WHERE id = ?", (handoff_id,)).fetchone())
    return row, traces
