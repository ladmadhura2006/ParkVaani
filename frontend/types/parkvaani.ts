export interface ParkingSlot {
  slot_id: string;
  zone: string;
  slot_type: string;
  status: "available" | "occupied";
  vehicle_plate: string | null;
  account_id: string | null;
  updated_at: string;
}

export interface Appointment {
  appointment_id: string;
  slot_id: string;
  account_id: string;
  vehicle_plate: string;
  booking_date: string;
  time_window: string;
  qr_pass_token: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface WrongParkingReport {
  report_id: string;
  slot_id: string;
  offending_plate: string;
  reported_by_account_id: string;
  description: string;
  status: string;
  created_at: string;
}

export interface CallTurnRow {
  id: number;
  session_id: string;
  turn_number: number;
  caller_transcript: string;
  assistant_reply: string;
  language_mode: string;
  intent: string;
  interrupted: number;
  stt_ms: number;
  llm_ms: number;
  db_ms: number;
  tts_ms: number;
  total_ms: number;
  input_tokens: number;
  output_tokens: number;
  tts_chars: number;
  cost_usd: number;
  provider: string;
  created_at: string;
}

export interface SecurityEventRow {
  id: number;
  session_id: string;
  account_id: string;
  event_type: string;
  detail: string;
  created_at: string;
}

export interface HandoffTicket {
  ticket_id: string;
  session_id: string;
  account_id: string;
  representative_online: number;
  status: string;
  transcript_summary: string;
  created_at: string;
}

export interface McpLogRow {
  id: number;
  session_id: string;
  tool_name: string;
  request: Record<string, unknown>;
  response: Record<string, unknown>;
  status: string;
  latency_ms: number;
  created_at: string;
}

export interface MetricsSummary {
  total_turns: number;
  resolved_calls_count: number;
  total_cost_usd: number;
  cost_per_resolved_call_usd: number;
  avg_total_ms: number;
  interrupted_turns: number;
  security_alerts: number;
}

export interface ParkVaaniSnapshot {
  session: {
    session_id: string;
    account_id: string;
    verified: number;
    call_state: string;
    representative_online: number;
    updated_at: string;
  };
  accounts: Array<{
    account_id: string;
    full_name: string;
    role: string;
    vehicle_plate: string;
  }>;
  slots: ParkingSlot[];
  appointments: Appointment[];
  wrong_parking_reports: WrongParkingReport[];
  call_turns: CallTurnRow[];
  security_events: SecurityEventRow[];
  handoff_tickets: HandoffTicket[];
  mcp_logs: McpLogRow[];
  knowledge_base: Array<{ kb_id: string; title: string; content: string }>;
  metrics_summary: MetricsSummary;
  providers: {
    stt: string;
    llm: string;
    tts: string;
  };
}

export interface GatePass {
  appointment_id: string;
  slot_id: string;
  zone: string;
  account_id: string;
  vehicle_plate: string;
  booking_date: string;
  time_window: string;
  qr_pass_token: string;
}

export interface TurnResponse {
  session_id: string;
  turn_number: number;
  caller_transcript: string;
  normalized_transcript: string;
  assistant_reply: string;
  account_id: string;
  verified: boolean;
  call_state: string;
  pending_confirmation: boolean;
  bg_context: "default" | "ev" | "wrong_parking" | "gate";
  gate_pass: GatePass | null;
  handoff_ticket: HandoffTicket | null;
  tts_audio_base64?: string | null;
  tts_mime_type?: string | null;
  metrics: {
    turn_number: number;
    intent: string;
    language_mode: string;
    provider: string;
    stt_ms: number;
    llm_ms: number;
    db_ms: number;
    tts_ms: number;
    total_ms: number;
    input_tokens: number;
    output_tokens: number;
    tts_chars: number;
    cost_usd: number;
  };
}

export interface ScenarioSpec {
  id: string;
  title: string;
  category: string;
  transcript: string;
  simulate_api_timeout: boolean;
  simulate_slot_taken: boolean;
  representative_online: boolean;
  interrupted_previous: boolean;
  expected: string;
}

export interface ScenarioResult {
  scenario_id: string;
  title: string;
  passed: boolean;
  note: string;
  intent: string;
  total_ms: number;
  reply: string;
}

export interface TranscriptItem {
  id: string;
  role: "caller" | "assistant" | "system";
  text: string;
  timestamp: string;
  interrupted?: boolean;
  meta?: string;
}
