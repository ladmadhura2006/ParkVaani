from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import ReturnDocument

from app.db.mongo import get_db
from app.dependencies import get_current_user
from app.models.common import parse_object_id
from app.schemas.task import TaskCreate, TaskOut, TaskUpdate

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])


def serialize_task(doc: dict) -> TaskOut:
    return TaskOut(
        id=str(doc["_id"]),
        title=doc["title"],
        description=doc.get("description"),
        status=doc["status"],
        priority=doc["priority"],
        due_date=doc.get("due_date"),
        category_id=doc.get("category_id"),
        owner_id=doc["owner_id"],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


@router.get("", response_model=list[TaskOut])
async def list_tasks(current_user: dict = Depends(get_current_user)):
    db = get_db()
    cursor = db.tasks.find({"owner_id": current_user["id"]}).sort("created_at", -1)
    docs = await cursor.to_list(length=200)
    return [serialize_task(d) for d in docs]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    current_user: dict = Depends(get_current_user),
):
    db = get_db()
    now = datetime.now(timezone.utc)
    doc = {
        **payload.model_dump(),
        "owner_id": current_user["id"],
        "created_at": now,
        "updated_at": now,
    }
    result = await db.tasks.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize_task(doc)


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(task_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    oid = parse_object_id(task_id)
    doc = await db.tasks.find_one({"_id": oid, "owner_id": current_user["id"]})
    if not doc:
        raise HTTPException(status_code=404, detail="Task not found.")
    return serialize_task(doc)


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: str,
    payload: TaskUpdate,
    current_user: dict = Depends(get_current_user),
):
    db = get_db()
    oid = parse_object_id(task_id)
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided for update.")
    updates["updated_at"] = datetime.now(timezone.utc)

    doc = await db.tasks.find_one_and_update(
        {"_id": oid, "owner_id": current_user["id"]},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Task not found.")
    return serialize_task(doc)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    oid = parse_object_id(task_id)
    result = await db.tasks.delete_one({"_id": oid, "owner_id": current_user["id"]})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Task not found.")
