"""
ParkVaani MCP Server (Model Context Protocol)
Exposes structured external service tools over JSON-RPC 2.0 (stdio & HTTP bridge):
  1. mcp_gate_anpr_lookup  - Query/sync ANPR gate camera entry logs against `slots` & `appointments`
  2. mcp_security_dispatch - Push visitor passes, wrong-parking alerts, or human handoff tickets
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

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = str(REPO_ROOT / "backend" / "parkvaani.db")

MCP_TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "mcp_gate_anpr_lookup",
        "description": (
            "Query or sync ANPR (Automatic Number Plate Recognition) gate logs and cross-check "
            "vehicle authorization against active ParkVaani slots and appointments."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "vehicle_plate": {"type": "string"},
                "slot_id": {"type": "string"},
                "gate_id": {"type": "string"},
                "record_sync_event": {"type": "boolean"},
                "limit": {"type": "integer", "default": 5},
            },
        },
    },
    {
        "name": "mcp_security_dispatch",
        "description": (
            "Push visitor gate passes, wrong-parking alerts, or human security handoff tickets "
            "to the Gate Security Desk."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "event_type": {
                    "type": "string",
                    "enum": [
                        "visitor_qr_pass",
                        "wrong_parking_alert",
                        "human_handoff",
                        "callback_ticket",
                    ],
                },
                "slot_id": {"type": "string"},
                "vehicle_plate": {"type": "string"},
                "account_id": {"type": "string"},
                "message": {"type": "string"},
                "representative_online": {"type": "boolean", "default": True},
            },
            "required": ["event_type", "message"],
        },
    },
]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _normalize_plate(plate: str | None) -> str:
    if not plate:
        return ""
    cleaned = "".join(ch for ch in plate.upper() if ch.isalnum() or ch == "-")
    return cleaned.strip("-")


def execute_mcp_gate_anpr_lookup(
    conn: sqlite3.Connection,
    args: dict[str, Any],
) -> dict[str, Any]:
    plate = _normalize_plate(args.get("vehicle_plate"))
    slot_id = str(args.get("slot_id") or args.get("bay_id") or "").upper().strip()
    gate_id = str(args.get("gate_id") or "").upper().strip()
    limit = max(1, min(int(args.get("limit") or 5), 20))
    record_sync = bool(args.get("record_sync_event", False))

    if record_sync and plate:
        appt = conn.execute(
            "SELECT slot_id FROM appointments WHERE REPLACE(UPPER(vehicle_plate), '-', '') = ? AND status = 'confirmed' LIMIT 1",
            (plate.replace("-", ""),),
        ).fetchone()
        pass_status = "visitor_pass" if appt else "unregistered_scan"
        matched_slot = appt["slot_id"] if appt else (slot_id or None)
        conn.execute(
            """
            INSERT INTO anpr_logs (log_id, gate_id, vehicle_plate, direction, matched_bay_id, pass_status, confidence, captured_at)
            VALUES (?, ?, ?, 'ENTRY', ?, ?, 0.97, ?)
            """,
            (
                f"ANPR-{uuid.uuid4().hex[:6].upper()}",
                gate_id or "GATE-1-ENTRY",
                plate,
                matched_slot,
                pass_status,
                _now_iso(),
            ),
        )

    clauses: list[str] = []
    params: list[Any] = []
    if plate:
        clauses.append("REPLACE(UPPER(vehicle_plate), '-', '') = ?")
        params.append(plate.replace("-", ""))
    if slot_id:
        clauses.append("UPPER(COALESCE(matched_bay_id, '')) = ?")
        params.append(slot_id)
    if gate_id:
        clauses.append("UPPER(gate_id) = ?")
        params.append(gate_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM anpr_logs {where_sql} ORDER BY captured_at DESC, log_id DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
    ]

    slot_state = None
    if slot_id:
        row = conn.execute("SELECT * FROM slots WHERE slot_id = ?", (slot_id,)).fetchone()
        if row:
            slot_state = dict(row)

    return {
        "status": "ok",
        "query": {"vehicle_plate": plate or None, "slot_id": slot_id or None},
        "matched_logs": rows,
        "slot_snapshot": slot_state,
    }


def execute_mcp_security_dispatch(
    conn: sqlite3.Connection,
    args: dict[str, Any],
) -> dict[str, Any]:
    event_type = str(args.get("event_type", "visitor_qr_pass"))
    slot_id = str(args.get("slot_id") or args.get("bay_id") or "").upper().strip() or None
    vehicle_plate = _normalize_plate(args.get("vehicle_plate")) or None
    account_id = str(args.get("account_id") or args.get("host_id") or "").upper().strip() or None
    message = str(args.get("message") or "").strip()
    rep_online = bool(args.get("representative_online", args.get("security_desk_online", True)))

    dispatch_id = f"DSP-{uuid.uuid4().hex[:6].upper()}"
    qr_token = (
        f"PV-PASS-{slot_id or 'GATE'}-{uuid.uuid4().hex[:4].upper()}"
        if event_type == "visitor_qr_pass"
        else None
    )
    channel = "Gate Security Desk" if rep_online else "Offline Callback Queue"
    status = "delivered" if rep_online else "queued_offline"
    now = _now_iso()

    conn.execute(
        """
        INSERT INTO security_dispatches (
            dispatch_id, event_type, bay_id, vehicle_plate, host_id,
            channel, payload_summary, qr_code_token, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dispatch_id,
            event_type,
            slot_id,
            vehicle_plate,
            account_id,
            channel,
            message,
            qr_token,
            status,
            now,
        ),
    )

    return {
        "status": "confirmed" if status == "delivered" else "queued_offline",
        "dispatch_id": dispatch_id,
        "event_type": event_type,
        "slot_id": slot_id,
        "vehicle_plate": vehicle_plate,
        "account_id": account_id,
        "channel": channel,
        "qr_code_token": qr_token,
        "dispatched_at": now,
    }


def handle_mcp_rpc(
    conn: sqlite3.Connection,
    method: str,
    params: dict[str, Any] | None = None,
    rpc_id: str | int | None = 1,
    session_id: str = "mcp-stdio",
) -> dict[str, Any]:
    params = params or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "parkvaani-gate-security-mcp", "version": "1.0.0"},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"tools": MCP_TOOLS_SPEC},
        }

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        args = dict(params.get("arguments") or {})
        start = time.perf_counter()

        try:
            if tool_name == "mcp_gate_anpr_lookup":
                payload = execute_mcp_gate_anpr_lookup(conn, args)
            elif tool_name == "mcp_security_dispatch":
                payload = execute_mcp_security_dispatch(conn, args)
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {"code": -32601, "message": f"Unknown MCP tool: {tool_name}"},
                }

            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            conn.execute(
                """
                INSERT INTO mcp_tool_logs (session_id, tool_name, request_json, response_json, status, latency_ms, created_at)
                VALUES (?, ?, ?, ?, 'success', ?, ?)
                """,
                (
                    session_id,
                    tool_name,
                    json.dumps(args),
                    json.dumps(payload),
                    latency_ms,
                    _now_iso(),
                ),
            )
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload)}],
                    "structuredContent": payload,
                    "isError": False,
                },
            }
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            conn.execute(
                """
                INSERT INTO mcp_tool_logs (session_id, tool_name, request_json, response_json, status, latency_ms, created_at)
                VALUES (?, ?, ?, ?, 'error', ?, ?)
                """,
                (
                    session_id,
                    tool_name,
                    json.dumps(args),
                    json.dumps({"error": str(exc)}),
                    latency_ms,
                    _now_iso(),
                ),
            )
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
    }


def run_stdio_server(db_path: str = DEFAULT_DB_PATH) -> None:
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        for line in sys.stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                req = json.loads(raw)
                resp = handle_mcp_rpc(
                    conn,
                    method=str(req.get("method", "")),
                    params=req.get("params") or {},
                    rpc_id=req.get("id"),
                )
                conn.commit()
            except Exception as exc:
                resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse/Execution error: {exc}"},
                }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    finally:
        conn.close()


if __name__ == "__main__":
    run_stdio_server()
