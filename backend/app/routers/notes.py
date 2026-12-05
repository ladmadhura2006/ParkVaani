from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import ReturnDocument

from app.db.mongo import get_db
from app.dependencies import get_current_user
from app.models.common import parse_object_id
from app.schemas.note import NoteCreate, NoteOut, NoteUpdate

router = APIRouter(prefix="/api/notes", tags=["Notes"])


def serialize_note(doc: dict) -> NoteOut:
    return NoteOut(
        id=str(doc["_id"]),
        title=doc["title"],
        content=doc.get("content", ""),
        tags=doc.get("tags", []),
        category_id=doc.get("category_id"),
        owner_id=doc["owner_id"],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


@router.get("", response_model=list[NoteOut])
async def list_notes(current_user: dict = Depends(get_current_user)):
    db = get_db()
    cursor = db.notes.find({"owner_id": current_user["id"]}).sort("updated_at", -1)
    docs = await cursor.to_list(length=200)
    return [serialize_note(d) for d in docs]


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: NoteCreate,
    current_user: dict = Depends(get_current_user),
):
    db = get_db()
    now = datetime.now(timezone.utc)
    data = payload.model_dump()
    data["title"] = data["title"].strip()
    data["tags"] = [tag.strip() for tag in data["tags"] if tag.strip()]
    doc = {
        **data,
        "owner_id": current_user["id"],
        "created_at": now,
        "updated_at": now,
    }
    result = await db.notes.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize_note(doc)


@router.get("/{note_id}", response_model=NoteOut)
async def get_note(note_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    oid = parse_object_id(note_id)
    doc = await db.notes.find_one({"_id": oid, "owner_id": current_user["id"]})
    if not doc:
        raise HTTPException(status_code=404, detail="Note not found.")
    return serialize_note(doc)


@router.patch("/{note_id}", response_model=NoteOut)
async def update_note(
    note_id: str,
    payload: NoteUpdate,
    current_user: dict = Depends(get_current_user),
):
    db = get_db()
    oid = parse_object_id(note_id)
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided for update.")

    if "title" in updates and isinstance(updates["title"], str):
        updates["title"] = updates["title"].strip()
    if "tags" in updates and isinstance(updates["tags"], list):
        updates["tags"] = [tag.strip() for tag in updates["tags"] if tag.strip()]

    updates["updated_at"] = datetime.now(timezone.utc)

    doc = await db.notes.find_one_and_update(
        {"_id": oid, "owner_id": current_user["id"]},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Note not found.")
    return serialize_note(doc)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(note_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    oid = parse_object_id(note_id)
    result = await db.notes.delete_one({"_id": oid, "owner_id": current_user["id"]})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Note not found.")
