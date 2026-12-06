import hashlib
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from app.core.config import settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    target = db_path or settings.SQLITE_DB_PATH
    conn = sqlite3.connect(target, check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_conn(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


PIN_HASH_ITERATIONS = 200_000


def hash_pin(pin: str) -> str:
    """Hash a 4-digit PIN with PBKDF2-HMAC-SHA256 + random salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", pin.encode("utf-8"), salt.encode("utf-8"), PIN_HASH_ITERATIONS
    )
    return f"{salt}${dk.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    """Verify a PIN against a stored hash. Supports legacy plaintext for migration."""
    clean = pin.strip()
    if "$" not in stored:
        # Legacy plaintext PIN (pre-migration). Constant-time compare.
        return secrets.compare_digest(clean, stored.strip())
    salt, expected = stored.split("$", 1)
    computed = hashlib.pbkdf2_hmac(
        "sha256", clean.encode("utf-8"), salt.encode("utf-8"), PIN_HASH_ITERATIONS
    ).hex()
    return secrets.compare_digest(computed, expected)


def _migrate_plaintext_pins(conn: sqlite3.Connection) -> None:
    """Hash any legacy plaintext PINs in-place without losing account data."""
    try:
        rows = conn.execute("SELECT account_id, pin FROM accounts").fetchall()
    except sqlite3.OperationalError:
        return
    for r in rows:
        stored = (r["pin"] or "").strip()
        if stored and "$" not in stored:
            conn.execute(
                "UPDATE accounts SET pin = ? WHERE account_id = ?",
                (hash_pin(stored), r["account_id"]),
            )
    conn.commit()


def init_db(reset: bool = False, db_path: str | None = None) -> None:
    target = db_path or settings.SQLITE_DB_PATH
    with get_conn(target) as conn:
        if reset:
            for tbl in (
                "security_dispatches",
                "anpr_logs",
                "mcp_tool_logs",
                "handoff_tickets",
                "security_events",
                "call_turns",
                "call_sessions",
                "knowledge_base",
                "wrong_parking_reports",
                "appointments",
                "slots",
                "accounts",
            ):
                conn.execute(f"DROP TABLE IF EXISTS {tbl};")

        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(schema_sql)

        # Safe migration: hash any legacy plaintext PINs without losing account data.
        _migrate_plaintext_pins(conn)
        # Safe migration: ensure resident-assistant KB entries exist.
        _ensure_kb_rows(conn)

        existing = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
        if existing == 0:
            _seed_clean_state(conn)


def _seed_clean_state(conn: sqlite3.Connection) -> None:
    """Seed only valid accounts, empty available slots (A1-B4), and grounded KB policies."""
    now = _now_iso()

    accounts = [
        ("A-402", "Aarav Mehta", "resident", hash_pin("1948"), "MH-02-EF-4020"),
        ("B-201", "Neha Kulkarni", "resident", hash_pin("7392"), "MH-01-ZZ-9988"),
        ("EMP-104", "Rohan Verma", "visitor", hash_pin("4821"), "MH-12-TW-3310"),
    ]
    conn.executemany(
        "INSERT INTO accounts (account_id, full_name, role, pin, vehicle_plate) VALUES (?, ?, ?, ?, ?)",
        accounts,
    )

    # All 8 bays (A1-B4) start cleanly Available with zero fake reservations
    slots = [
        ("A1", "Zone A", "Visitor", "available", None, None, now),
        ("A2", "Zone A", "Visitor", "available", None, None, now),
        ("A3", "Zone A", "Four-Wheeler", "available", None, None, now),
        ("A4", "Zone A", "Two-Wheeler", "available", None, None, now),
        ("B1", "Zone B", "EV", "available", None, None, now),
        ("B2", "Zone B", "EV", "available", None, None, now),
        ("B3", "Zone B", "Visitor", "available", None, None, now),
        ("B4", "Zone B", "Two-Wheeler", "available", None, None, now),
    ]
    conn.executemany(
        """
        INSERT INTO slots (slot_id, zone, slot_type, status, vehicle_plate, account_id, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        slots,
    )

    kb_rows = [
        (
            "KB-01",
            "Visitor Parking Hours & Fees",
            "visitor,hours,timing,time,fee,charge,free,kitna,baje,open,close",
            "Visitor parking is open daily from 06:00 AM to 11:00 PM. The first 6 hours are free for registered host visitors, and ₹50/hour applies thereafter. Up to 2 concurrent visitor slots are allowed per resident or employee ID.",
        ),
        (
            "KB-02",
            "Overnight Parking Rules",
            "overnight,night,raat,stay,pass,approval,overflow",
            "Overnight visitor parking (11:00 PM to 06:00 AM) requires Gate Security pre-approval and an overnight overflow pass costing ₹200 per night.",
        ),
        (
            "KB-03",
            "EV Charging Rules & Tariff",
            "ev,electric,charger,charging,tariff,kwh,rate,idle,b1,b2",
            "EV bays B1 and B2 provide 7.4kW/22kW charging at ₹14/kWh for residents and ₹18/kWh for visitors. Vehicles must vacate within 30 minutes after full charge to avoid a ₹100/hour idle fee.",
        ),
        (
            "KB-04",
            "Wrong Parking & Two-Wheeler Zoning",
            "wrong,unauthorized,two wheeler,bike,scooter,four wheeler,car,penalty,fine,clamp",
            "Two-wheelers must use designated Two-Wheeler bays (A4, B4). Parking an unauthorized car in an EV or Two-Wheeler bay incurs a ₹500 penalty and wheel-clamp notice after 20 minutes.",
        ),
    ]
    conn.executemany(
        "INSERT INTO knowledge_base (kb_id, title, keywords, content) VALUES (?, ?, ?, ?)",
        kb_rows,
    )

    conn.execute(
        """
        INSERT INTO call_sessions (
            session_id, account_id, verified, call_state, pending_action_json, representative_online, updated_at
        ) VALUES (?, ?, 0, 'Ready', ?, 1, ?)
        """,
        ("demo-session", settings.DEFAULT_HOST_ID, json.dumps({}), now),
    )


def _ensure_kb_rows(conn: sqlite3.Connection) -> None:
    """Idempotently add resident-assistant KB entries (safe migration)."""
    extra = [
        (
            "KB-05",
            "Visitor Parking Arrangement",
            "visitor,guest,mehmaan,arrange,arrival,coming,book,slot,pass,qr",
            "To arrange visitor parking: check free visitor bays, book a slot with vehicle plate and arrival time, "
            "and a QR gate pass is issued. Visitors must use the booked bay and time window; expired passes are rejected at the gate.",
        ),
        (
            "KB-06",
            "Wrong / Occupied Parking Procedure",
            "wrong,occupied,another,vehicle,report,security,anpr,galat",
            "If your bay is occupied by another vehicle, file a wrong-parking report with the bay number and offending plate. "
            "Gate security is alerted and can verify via ANPR; for immediate help connect to a guard.",
        ),
        (
            "KB-07",
            "No Available Space Guidance",
            "no space,full,occupied,alternative,time,zone,waitlist,overnight",
            "If no bay is free, try a different time or zone. Overnight parking (23:00-06:00) requires gate security "
            "pre-approval and an overflow pass. For persistent shortages contact the society office.",
        ),
        (
            "KB-08",
            "QR Gate Pass Issues",
            "qr,pass,gate,scan,reject,invalid,expired,manual",
            "If a QR pass is rejected, check the booking time window and vehicle plate match. Expired or mismatched passes "
            "are rejected at the gate; contact gate security for manual verification.",
        ),
        (
            "KB-09",
            "EV Charging Troubleshooting",
            "ev,charger,charging,fault,broken,maintenance,issue",
            "EV bays B1/B2: 7.4kW/22kW charging at Rs 14/kWh residents and Rs 18/kWh visitors; vacate within 30 minutes "
            "after full charge. If a charger is faulty, report to society maintenance or gate security.",
        ),
        (
            "KB-10",
            "Contacts and Escalation",
            "contact,society,office,manager,maintenance,security,guard,emergency,complaint",
            "For parking, entry and security issues contact Gate Security. For society management, maintenance or billing "
            "issues contact the Society Office/Manager. For emergencies call local emergency services.",
        ),
    ]
    for row in extra:
        exists = conn.execute("SELECT 1 FROM knowledge_base WHERE kb_id = ?", (row[0],)).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO knowledge_base (kb_id, title, keywords, content) VALUES (?, ?, ?, ?)",
                row,
            )
    conn.commit()


def ensure_session(conn: sqlite3.Connection, session_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM call_sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
    if row:
        return row
    now = _now_iso()
    conn.execute(
        """
        INSERT INTO call_sessions (
            session_id, account_id, verified, call_state, pending_action_json, representative_online, updated_at
        ) VALUES (?, ?, 0, 'Ready', ?, 1, ?)
        """,
        (session_id, settings.DEFAULT_HOST_ID, json.dumps({}), now),
    )
    return conn.execute(
        "SELECT * FROM call_sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
