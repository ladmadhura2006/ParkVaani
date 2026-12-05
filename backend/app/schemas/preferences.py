from typing import Literal, Optional

from pydantic import BaseModel

ThemeOption = Literal["light", "dark", "system"]
TaskPriority = Literal["low", "medium", "high"]


class PreferencesUpdate(BaseModel):
    theme: Optional[ThemeOption] = None
    compact_mode: Optional[bool] = None
    default_task_priority: Optional[TaskPriority] = None
    daily_digest_enabled: Optional[bool] = None


class PreferencesOut(BaseModel):
    theme: ThemeOption = "light"
    compact_mode: bool = False
    default_task_priority: TaskPriority = "medium"
    daily_digest_enabled: bool = True
