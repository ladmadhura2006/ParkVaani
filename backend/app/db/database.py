import json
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

        existing = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
        if existing == 0:
            _seed_clean_state(conn)


def _seed_clean_state(conn: sqlite3.Connection) -> None:
    """Seed only valid accounts, empty available slots (A1-B4), and grounded KB policies."""
    now = _now_iso()

    accounts = [
        ("A-402", "Aarav Mehta", "resident", "1948", "MH-02-EF-4020"),
        ("B-201", "Neha Kulkarni", "resident", "7392", "MH-01-ZZ-9988"),
        ("EMP-104", "Rohan Verma", "visitor", "4821", "MH-12-TW-3310"),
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
