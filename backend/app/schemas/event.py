from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


def _validate_iso_with_tz(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            "Datetime must be a valid ISO-8601 string with timezone."
        ) from exc
    if parsed.tzinfo is None:
        raise ValueError("Datetime must include timezone information.")
    return value


class EventCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    starts_at: str = Field(..., min_length=1)
    ends_at: Optional[str] = None
    location: Optional[str] = Field(default=None, max_length=160)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def check_timezone_iso(cls, value: Optional[str]) -> Optional[str]:
        return _validate_iso_with_tz(value)


class EventUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    starts_at: Optional[str] = Field(default=None, min_length=1)
    ends_at: Optional[str] = None
    location: Optional[str] = Field(default=None, max_length=160)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def check_timezone_iso(cls, value: Optional[str]) -> Optional[str]:
        return _validate_iso_with_tz(value)


class EventOut(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    starts_at: str
    ends_at: Optional[str] = None
    location: Optional[str] = None
    owner_id: str
    created_at: datetime
    updated_at: datetime
