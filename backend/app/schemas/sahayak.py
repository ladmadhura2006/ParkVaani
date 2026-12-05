from typing import Any, Literal
from pydantic import BaseModel, Field


class TurnRequest(BaseModel):
    session_id: str = Field(default="demo-session", min_length=1, max_length=64)
    transcript: str = Field(default="", max_length=2000)
    audio_base64: str | None = None
    stt_confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    pause_ms: int = Field(default=450, ge=0, le=30000)
    stt_latency_ms: int = Field(default=95, ge=0, le=10000)
    caller_id: str | None = None
    pin_input: str | None = None
    barge_in: bool = False
    language_hint: str = "hinglish"
    simulate_api_timeout: bool = False
    human_agent_available: bool = True


class ToolTrace(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    status: Literal["ok", "blocked", "error"]
    result_summary: str


class PacingState(BaseModel):
    tts_rate: float
    pace_label: Literal["Normal", "Calm Slow", "Extra Calm"]
    simplified_mode: bool
    hesitation_score: int
    clear_streak: int
    reason: str


class SecurityStatus(BaseModel):
    guardrail_status: Literal[
        "SAFE",
        "PIN_REQUIRED",
        "PIN_VERIFIED",
        "INJECTION_BLOCKED",
        "SLOT_TAMPER_BLOCKED",
        "PRIVACY_BLOCKED",
        "API_TIMEOUT",
    ]
    pin_verified: bool
    caller_verified: bool
    blocked_reason: str | None = None


class LatencyBreakdown(BaseModel):
    stt_ms: int
    llm_ms: int
    tts_ms: int
    total_ms: int


class CostTelemetry(BaseModel):
    turn_cost_usd: float
    total_call_cost_usd: float
    resolved_calls: int = 0
    cost_per_resolved_call_usd: float = 0.0
    cache_hit: bool
    provider_stt: str
    provider_llm: str
    provider_tts: str


class WhatsAppActionRequest(BaseModel):
    notification_id: str | None = None
    booking_id: str
    decision: Literal["approved", "change_requested"]
    family_note: str = ""


class BargeInRequest(BaseModel):
    session_id: str = "demo-session"
    interrupted_text: str = ""


class PinVerifyRequest(BaseModel):
    session_id: str = "demo-session"
    pin: str = Field(min_length=4, max_length=8)
    caller_id: str | None = None


class ImprovementDecisionRequest(BaseModel):
    proposal_id: str
    decision: Literal["approve", "reject"]


class McpJsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = 1
    method: str
    params: dict[str, Any] = Field(default_factory=dict)


class TurnResponse(BaseModel):
    session_id: str
    turn_id: str
    user_transcript: str
    assistant_reply: str
    tts_audio_base64: str | None = None
    tts_mime_type: str | None = None
    pacing: PacingState
    security: SecurityStatus
    latency: LatencyBreakdown
    cost: CostTelemetry
    tools_executed: list[ToolTrace] = Field(default_factory=list)
    active_booking_id: str | None = None
