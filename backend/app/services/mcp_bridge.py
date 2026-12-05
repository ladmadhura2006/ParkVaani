import json
import sqlite3
from typing import Any

from app.services import tools

MCP_TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "sahayak_check_slots",
        "description": "Query verified available healthcare appointment slots from SQLite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "service_type": {
                    "type": "string",
                    "enum": ["lab_visit", "bp_checkup", "doctor_checkup", "caregiver_visit", "pharmacy_refill"],
                },
                "fasting_required": {"type": "boolean"},
            },
        },
    },
    {
        "name": "sahayak_book_appointment",
        "description": "Atomically reserve an available slot and dispatch a family WhatsApp approval card.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slot_id": {"type": "string"},
                "fasting_required": {"type": "boolean"},
                "notes": {"type": "string"},
            },
            "required": ["slot_id"],
        },
    },
    {
        "name": "sahayak_get_patient_summary",
        "description": "Fetch verified caller's active bookings and family approval statuses for external MCP care context.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sahayak_escalate_human",
        "description": "Escalate the conversation to a human care desk with a structured call summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "human_available": {"type": "boolean"},
            },
            "required": ["reason"],
        },
    },
]


def handle_mcp_rpc(
    conn: sqlite3.Connection,
    method: str,
    params: dict[str, Any],
    rpc_id: str | int | None = 1,
) -> dict[str, Any]:
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "sahayak-care-mcp", "version": "1.0.0"},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"tools": MCP_TOOLS_SPEC},
        }

    if method == "tools/call":
        tool_name = params.get("name", "")
        args = params.get("arguments") or {}

        if tool_name == "sahayak_check_slots":
            rows, _ = tools.check_slots(
                conn,
                service_type=args.get("service_type"),
                fasting_required=bool(args.get("fasting_required", False)),
            )
            payload = {"available_slots": rows}
        elif tool_name == "sahayak_book_appointment":
            bk, _, err = tools.book_appointment(
                conn,
                slot_id=str(args.get("slot_id", "")),
                fasting_required=bool(args.get("fasting_required", False)),
                fasting_confirmed=bool(args.get("fasting_required", False)),
                notes=str(args.get("notes", "Booked via MCP tools/call")),
            )
            payload = {"booking": bk, "error": err}
        elif tool_name == "sahayak_get_patient_summary":
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, service_type, provider_name, slot_date, slot_time, status, family_status FROM bookings ORDER BY updated_at DESC LIMIT 5"
                ).fetchall()
            ]
            payload = {"active_bookings": rows}
        elif tool_name == "sahayak_escalate_human":
            ho, _ = tools.escalate_to_human(
                conn,
                session_id="mcp-bridge",
                reason=str(args.get("reason", "MCP escalation")),
                human_available=bool(args.get("human_available", True)),
            )
            payload = {"handoff": ho}
        else:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {"code": -32601, "message": f"Unknown MCP tool: {tool_name}"},
            }

        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload)}],
                "isError": False,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
    }
