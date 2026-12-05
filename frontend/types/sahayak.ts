export interface PacingState {
  tts_rate: number;
  pace_label: "Normal" | "Calm Slow" | "Extra Calm";
  simplified_mode: boolean;
  hesitation_score: number;
  clear_streak: number;
  reason: string;
}

export interface SecurityStatus {
  guardrail_status:
    | "SAFE"
    | "PIN_REQUIRED"
    | "PIN_VERIFIED"
    | "INJECTION_BLOCKED"
    | "SLOT_TAMPER_BLOCKED"
    | "PRIVACY_BLOCKED"
    | "API_TIMEOUT";
  pin_verified: boolean;
  caller_verified: boolean;
  blocked_reason?: string | null;
}

export interface LatencyBreakdown {
  stt_ms: number;
  llm_ms: number;
  tts_ms: number;
  total_ms: number;
}

export interface CostTelemetry {
  turn_cost_usd: number;
  total_call_cost_usd: number;
  resolved_calls: number;
  cost_per_resolved_call_usd: number;
  cache_hit: boolean;
  provider_stt: string;
  provider_llm: string;
  provider_tts: string;
}

export interface ToolTrace {
  tool_name: string;
  arguments: Record<string, unknown>;
  status: "ok" | "blocked" | "error";
  result_summary: string;
}

export interface TurnResponse {
  session_id: string;
  turn_id: string;
  user_transcript: string;
  assistant_reply: string;
  tts_audio_base64?: string | null;
  tts_mime_type?: string | null;
  pacing: PacingState;
  security: SecurityStatus;
  latency: LatencyBreakdown;
  cost: CostTelemetry;
  tools_executed: ToolTrace[];
  active_booking_id?: string | null;
}

export interface SlotRecord {
  id: string;
  service_type: string;
  provider_name: string;
  visit_mode: string;
  slot_date: string;
  slot_time: string;
  is_fasting_friendly: number;
  is_booked: number;
  price_inr: number;
}

export interface BookingRecord {
  id: string;
  slot_id: string;
  patient_name: string;
  service_type: string;
  provider_name: string;
  slot_date: string;
  slot_time: string;
  fasting_required: number;
  fasting_confirmed: number;
  notes: string;
  status: string;
  family_status: string;
  family_note: string;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppNotification {
  id: string;
  booking_id: string;
  recipient_name: string;
  recipient_phone: string;
  action_type: string;
  message_text: string;
  approval_status: string;
  delivery_channel: string;
  family_note: string;
  created_at: string;
  updated_at: string;
}

export interface TelemetryLog {
  id: string;
  session_id: string;
  turn_number: number;
  user_transcript: string;
  assistant_reply: string;
  stt_ms: number;
  llm_ms: number;
  tts_ms: number;
  total_ms: number;
  turn_cost_usd: number;
  cache_hit: number;
  guardrail_status: string;
  tts_rate: number;
  pace_label: string;
  simplified_mode: number;
  barge_in: number;
  provider_stt: string;
  provider_llm: string;
  provider_tts: string;
  tools: ToolTrace[];
  created_at: string;
}

export interface HandoffLog {
  id: string;
  session_id: string;
  reason: string;
  human_available: number;
  summary_text: string;
  status: string;
  created_at: string;
}

export interface ImprovementEvent {
  id: string;
  session_id: string;
  transcript: string;
  gap_type: string;
  theme: string;
  resolved: number;
  created_at: string;
}

export interface ImprovementProposal {
  id: string;
  theme: string;
  gap_count: number;
  recommended_faq_id: string;
  recommended_topic: string;
  recommended_keywords_json: string;
  recommended_answer_normal: string;
  recommended_answer_simple: string;
  regression_test_input: string;
  validation_passed: number;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface McpToolSpec {
  name: string;
  description: string;
}

export interface SessionState {
  session_id: string;
  patient_name: string;
  caregiver_name: string;
  pin_verified: number;
  caller_verified: number;
  tts_rate: number;
  pace_label: string;
  simplified_mode: number;
  hesitation_score: number;
  clear_streak: number;
  total_call_cost_usd: number;
  resolved_calls: number;
  barge_in_count: number;
  turn_count: number;
  active_booking_id: string | null;
}

export interface SahayakSnapshot {
  session: SessionState;
  slots: SlotRecord[];
  bookings: BookingRecord[];
  whatsapp_notifications: WhatsAppNotification[];
  telemetry: TelemetryLog[];
  handoffs: HandoffLog[];
  improvement: {
    events: ImprovementEvent[];
    proposals: ImprovementProposal[];
    rollback_available: boolean;
  };
  mcp_tools: McpToolSpec[];
  providers: {
    stt: string;
    llm: string;
    tts: string;
    whatsapp: string;
  };
}

export interface ChatTurnMessage {
  id: string;
  role: "senior" | "sahayak" | "system";
  text: string;
  timestamp: string;
  badge?: string;
  ttsRate?: number;
  cacheHit?: boolean;
  guardrailStatus?: string;
}
