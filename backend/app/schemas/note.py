from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class NoteCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    content: str = Field(default="", max_length=10000)
    tags: list[str] = Field(default_factory=list)
    category_id: Optional[str] = None


class NoteUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    content: Optional[str] = Field(default=None, max_length=10000)
    tags: Optional[list[str]] = None
    category_id: Optional[str] = None


class NoteOut(BaseModel):
    id: str
    title: str
    content: str = ""
    tags: list[str] = Field(default_factory=list)
    category_id: Optional[str] = None
    owner_id: str
    created_at: datetime
    updated_at: datetime
