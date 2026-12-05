from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo import ReturnDocument

from app.db.mongo import get_db
from app.dependencies import get_current_user
from app.schemas.preferences import PreferencesOut, PreferencesUpdate

router = APIRouter(prefix="/api/preferences", tags=["Preferences"])

DEFAULT_PREFS = PreferencesOut()


def serialize_preferences(doc: dict | None) -> PreferencesOut:
    if not doc:
        return DEFAULT_PREFS
    return PreferencesOut(
        theme=doc.get("theme", DEFAULT_PREFS.theme),
        compact_mode=bool(doc.get("compact_mode", DEFAULT_PREFS.compact_mode)),
        default_task_priority=doc.get(
            "default_task_priority", DEFAULT_PREFS.default_task_priority
        ),
        daily_digest_enabled=bool(
            doc.get("daily_digest_enabled", DEFAULT_PREFS.daily_digest_enabled)
        ),
    )


@router.get("", response_model=PreferencesOut)
async def get_preferences(current_user: dict = Depends(get_current_user)):
    db = get_db()
    doc = await db.preferences.find_one({"owner_id": current_user["id"]})
    return serialize_preferences(doc)


@router.patch("", response_model=PreferencesOut)
async def update_preferences(
    payload: PreferencesUpdate,
    current_user: dict = Depends(get_current_user),
):
    db = get_db()
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    if not updates:
        raise HTTPException(
            status_code=400, detail="No fields provided for update."
        )

    updates["updated_at"] = datetime.now(timezone.utc)

    defaults = DEFAULT_PREFS.model_dump()
    insert_defaults = {
        key: value for key, value in defaults.items() if key not in updates
    }
    insert_defaults["owner_id"] = current_user["id"]

    doc = await db.preferences.find_one_and_update(
        {"owner_id": current_user["id"]},
        {
            "$set": updates,
            "$setOnInsert": insert_defaults,
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return serialize_preferences(doc)
