-- ParkVaani Database Schema (SQLite WAL & PostgreSQL-compatible core DDL)
-- Zero dummy bookings or logs: appointments, wrong_parking_reports, call_turns,
-- security_events, and handoff_tickets all start empty at initialization.

CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL,           -- resident | visitor | employee | security
    pin TEXT NOT NULL,
    vehicle_plate TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS slots (
    slot_id TEXT PRIMARY KEY,     -- A1..A4, B1..B4
    zone TEXT NOT NULL,           -- Zone A | Zone B
    slot_type TEXT NOT NULL,      -- Visitor | EV | Two-Wheeler | Four-Wheeler
    status TEXT NOT NULL,         -- available | occupied
    vehicle_plate TEXT,
    account_id TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    appointment_id TEXT PRIMARY KEY,
    slot_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    vehicle_plate TEXT NOT NULL,
    booking_date TEXT NOT NULL,
    time_window TEXT NOT NULL,
    qr_pass_token TEXT NOT NULL,
    status TEXT NOT NULL,         -- confirmed | cancelled
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (slot_id) REFERENCES slots(slot_id),
    FOREIGN KEY (account_id) REFERENCES accounts(account_id)
);

CREATE TABLE IF NOT EXISTS wrong_parking_reports (
    report_id TEXT PRIMARY KEY,
    slot_id TEXT NOT NULL,
    offending_plate TEXT NOT NULL,
    reported_by_account_id TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL,         -- open | resolved
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_base (
    kb_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    keywords TEXT NOT NULL,
    content TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS call_sessions (
    session_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    call_state TEXT NOT NULL DEFAULT 'Ready', -- Ready | Listening | Speaking | Interrupted | Human Handoff Requested | Ended
    pending_action_json TEXT NOT NULL DEFAULT '{}',
    representative_online INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS call_turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    turn_number INTEGER NOT NULL,
    caller_transcript TEXT NOT NULL,
    assistant_reply TEXT NOT NULL,
    language_mode TEXT NOT NULL,
    intent TEXT NOT NULL,
    interrupted INTEGER NOT NULL DEFAULT 0,
    stt_ms INTEGER NOT NULL,
    llm_ms INTEGER NOT NULL,
    db_ms INTEGER NOT NULL,
    tts_ms INTEGER NOT NULL,
    total_ms INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    tts_chars INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    provider TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS handoff_tickets (
    ticket_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    representative_online INTEGER NOT NULL,
    status TEXT NOT NULL,         -- Live Handoff Requested | Offline Callback Queued
    transcript_summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mcp_tool_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    request_json TEXT NOT NULL,
    response_json TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS anpr_logs (
    log_id TEXT PRIMARY KEY,
    gate_id TEXT NOT NULL,
    vehicle_plate TEXT NOT NULL,
    direction TEXT NOT NULL,
    matched_bay_id TEXT,
    pass_status TEXT NOT NULL,
    confidence REAL NOT NULL,
    captured_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_dispatches (
    dispatch_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    bay_id TEXT,
    vehicle_plate TEXT,
    host_id TEXT,
    channel TEXT NOT NULL,
    payload_summary TEXT NOT NULL,
    qr_code_token TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
