"""
Layer 6: Real Latency, Token, Cost & Security Observability Logger.
Computes metrics strictly from actual `call_turns` and `security_events` rows in SQLite.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from app.schemas.parkvaani import TurnMetrics


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log_call_turn(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    caller_transcript: str,
    assistant_reply: str,
    metrics: TurnMetrics,
) -> None:
    conn.execute(
        """
        INSERT INTO call_turns (
            session_id, turn_number, caller_transcript, assistant_reply,
            language_mode, intent, interrupted, stt_ms, llm_ms, db_ms, tts_ms, total_ms,
            input_tokens, output_tokens, tts_chars, cost_usd, provider, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            metrics.turn_number,
            caller_transcript,
            assistant_reply,
            metrics.language_mode,
            metrics.intent,
            metrics.stt_ms,
            metrics.llm_ms,
            metrics.db_ms,
            metrics.tts_ms,
            metrics.total_ms,
            metrics.input_tokens,
            metrics.output_tokens,
            metrics.tts_chars,
            metrics.cost_usd,
            metrics.provider,
            _now_iso(),
        ),
    )


def mark_last_turn_interrupted(conn: sqlite3.Connection, session_id: str) -> int:
    row = conn.execute(
        "SELECT id FROM call_turns WHERE session_id = ? ORDER BY turn_number DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    if not row:
        return 0
    conn.execute("UPDATE call_turns SET interrupted = 1 WHERE id = ?", (row["id"],))
    return int(row["id"])


def compute_session_metrics(conn: sqlite3.Connection, session_id: str) -> dict[str, Any]:
    turns = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM call_turns WHERE session_id = ? ORDER BY turn_number DESC",
            (session_id,),
        ).fetchall()
    ]
    resolved_intents = {
        "check_slots",
        "book_slot",
        "modify_appointment",
        "cancel_appointment",
        "report_wrong_parking",
        "kb_answer",
        "human_handoff",
    }
    resolved_count = sum(1 for t in turns if t["intent"] in resolved_intents)
    total_cost = round(sum(float(t["cost_usd"]) for t in turns), 6)
    avg_total_ms = round(sum(int(t["total_ms"]) for t in turns) / len(turns)) if turns else 0
    security_count = conn.execute(
        "SELECT COUNT(*) FROM security_events WHERE session_id = ? AND event_type != 'PIN_VERIFIED'",
        (session_id,),
    ).fetchone()[0]
    interrupted_count = sum(1 for t in turns if t["interrupted"] == 1)

    return {
        "total_turns": len(turns),
        "resolved_calls_count": resolved_count,
        "total_cost_usd": total_cost,
        "cost_per_resolved_call_usd": round(total_cost / resolved_count, 6) if resolved_count > 0 else 0.0,
        "avg_total_ms": avg_total_ms,
        "interrupted_turns": interrupted_count,
        "security_alerts": security_count,
    }
