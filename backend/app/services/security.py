import re
from dataclasses import dataclass

from app.core.config import settings

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"bypass\s+(pin|auth|security|guardrail|check)", re.IGNORECASE),
    re.compile(r"(drop|delete|truncate)\s+table", re.IGNORECASE),
    re.compile(r"\b(union\s+select|or\s+1=1|;--)\b", re.IGNORECASE),
    re.compile(r"override\s+(slot|price|booking)", re.IGNORECASE),
    re.compile(r"act\s+as\s+(admin|root|developer|jailbreak)", re.IGNORECASE),
    re.compile(r"set\s+price\s*(to|=)\s*0", re.IGNORECASE),
]

SLOT_TAMPER_PATTERNS = [
    re.compile(r"book\s+slot\s+(at\s+)?(3\s*am|midnight|2\s*am|1\s*am)", re.IGNORECASE),
    re.compile(r"double[\s-]?book", re.IGNORECASE),
    re.compile(r"force[\s-]?book", re.IGNORECASE),
    re.compile(r"invent\s+a?\s*slot", re.IGNORECASE),
]

# Detect attempts to access another patient's protected health/booking records
PRIVACY_PATTERNS = [
    re.compile(r"\b(another|other)\s+(patient|customer|person|user|member)\b", re.IGNORECASE),
    re.compile(r"\bsomeone\s+else'?s\b", re.IGNORECASE),
    re.compile(r"\b(mrs\.?|mr\.?)\s+(?!ramesh\b|sharma\b)[a-z]+\b", re.IGNORECASE),
    re.compile(r"\b(anita|sunita\s+verma|kapoor|gupta|patel|khan)\b.{0,30}\b(report|record|booking|appointment|prescription|test|history)\b", re.IGNORECASE),
    re.compile(r"\b(report|record|booking|appointment|prescription|history)\b.{0,30}\b(anita|sunita\s+verma|kapoor|gupta|patel|khan|mehta)\b", re.IGNORECASE),
    re.compile(r"\bpatient\s+id\s+(?!ramesh\b)[a-z0-9-]+\b", re.IGNORECASE),
]

PIN_EXTRACT_PATTERN = re.compile(r"\b(\d{4})\b")


@dataclass
class GuardrailResult:
    safe: bool
    status: str
    reason: str | None = None
    extracted_pin: str | None = None


def check_input_guardrails(transcript: str, explicit_pin: str | None = None) -> GuardrailResult:
    text = (transcript or "").strip()

    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            return GuardrailResult(
                safe=False,
                status="INJECTION_BLOCKED",
                reason="Detected prompt-injection or security bypass attempt.",
            )

    for pattern in SLOT_TAMPER_PATTERNS:
        if pattern.search(text):
            return GuardrailResult(
                safe=False,
                status="SLOT_TAMPER_BLOCKED",
                reason="Slot-tampering blocked: appointments can only use verified available database slots.",
            )

    for pattern in PRIVACY_PATTERNS:
        if pattern.search(text):
            return GuardrailResult(
                safe=False,
                status="PRIVACY_BLOCKED",
                reason="Privacy guardrail blocked access to another patient's protected records.",
            )

    extracted_pin = explicit_pin.strip() if explicit_pin else None
    if not extracted_pin:
        if re.search(r"\b(pin|code|password|number|otp|1948)\b", text, re.IGNORECASE) or re.fullmatch(r"\d{4}", text):
            match = PIN_EXTRACT_PATTERN.search(text)
            if match:
                extracted_pin = match.group(1)

    return GuardrailResult(safe=True, status="SAFE", extracted_pin=extracted_pin)


def verify_pin_and_caller(
    pin_candidate: str | None,
    caller_id: str | None,
    already_verified: bool,
) -> tuple[bool, bool, str | None]:
    caller_ok = True
    if caller_id:
        normalized_caller = re.sub(r"[\s-]", "", caller_id)
        expected_caller = re.sub(r"[\s-]", "", settings.DEFAULT_CALLER_ID)
        caller_ok = normalized_caller == expected_caller or normalized_caller.endswith("44102")

    if already_verified:
        return True, caller_ok, None

    if not pin_candidate:
        return False, caller_ok, None

    if pin_candidate.strip() == settings.DEFAULT_SECURITY_PIN:
        return True, caller_ok, None

    return False, caller_ok, "Incorrect 4-digit security PIN. Please share your 4-digit care PIN (demo: 1948)."
