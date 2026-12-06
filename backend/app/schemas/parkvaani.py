from typing import Any, Literal
from pydantic import BaseModel, Field


class TurnRequest(BaseModel):
    session_id: str = "demo-session"
    transcript: str = Field(..., min_length=1)
    account_id: str | None = None
    audio_base64: str | None = None
    stt_ms: int = 0
    stt_confidence: float = 1.0
    interrupted_previous: bool = False
    representative_online: bool = True
    simulate_api_timeout: bool = False
    simulate_slot_taken: bool = False


class TurnMetrics(BaseModel):
    turn_number: int
    intent: str
    language_mode: Literal["english", "hinglish", "hindi_roman"]
    provider: str
    stt_ms: int
    llm_ms: int
    db_ms: int
    tts_ms: int
    total_ms: int
    input_tokens: int
    output_tokens: int
    tts_chars: int
    cost_usd: float


class TurnResponse(BaseModel):
    session_id: str
    turn_number: int
    caller_transcript: str
    normalized_transcript: str
    assistant_reply: str
    account_id: str
    verified: bool
    call_state: str
    pending_confirmation: bool = False
    bg_context: Literal["default", "ev", "wrong_parking", "gate"] = "default"
    gate_pass: dict[str, Any] | None = None
    handoff_ticket: dict[str, Any] | None = None
    tts_audio_base64: str | None = None
    tts_mime_type: str | None = None
    metrics: TurnMetrics


class ScenarioRunRequest(BaseModel):
    scenario_id: str | None = None
    session_id: str = "eval-suite"


class PassShareRequest(BaseModel):
    session_id: str = "demo-session"
    appointment_id: str
    channel: str = "WhatsApp"


class VerifyAccountRequest(BaseModel):
    session_id: str = "demo-session"
    account_id: str = Field(..., min_length=1, max_length=32)
    pin: str = Field(..., pattern=r"^\d{4}$")


class InterruptRequest(BaseModel):
    session_id: str = "demo-session"


class CallStateRequest(BaseModel):
    session_id: str = "demo-session"
    call_state: Literal["Ready", "Listening", "Speaking", "Interrupted", "Human Handoff Requested", "Ended"]
    representative_online: bool | None = None


class McpJsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = 1
    method: str
    params: dict[str, Any] = Field(default_factory=dict)
