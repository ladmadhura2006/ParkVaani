from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.db.mongo import get_db
from app.dependencies import get_current_user
from app.models.common import parse_object_id
from app.schemas.document import DocumentOut
from app.services.storage_service import (
    delete_local_document,
    sanitize_filename,
    save_local_document,
)

router = APIRouter(prefix="/api/documents", tags=["Documents"])

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "text/x-markdown",
}
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB


def serialize_document(doc: dict) -> DocumentOut:
    return DocumentOut(
        id=str(doc["_id"]),
        filename=doc["filename"],
        content_type=doc.get("content_type", "application/octet-stream"),
        size_bytes=int(doc["size_bytes"]),
        status=doc.get("status", "uploaded"),
        owner_id=doc["owner_id"],
        created_at=doc["created_at"],
    )


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    safe_name = sanitize_filename(file.filename or "upload.txt")
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS or (
        file.content_type and file.content_type not in ALLOWED_CONTENT_TYPES
    ):
        await file.close()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed: PDF, TXT, and Markdown (.md).",
        )

    raw_bytes = await file.read(MAX_FILE_BYTES + 1)
    await file.close()

    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(raw_bytes) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File exceeds 5 MB size limit.",
        )

    storage_provider, storage_key = save_local_document(
        owner_id=current_user["id"],
        safe_name=safe_name,
        raw_bytes=raw_bytes,
    )

    db = get_db()
    now = datetime.now(timezone.utc)
    doc = {
        "filename": safe_name,
        "content_type": file.content_type,
        "size_bytes": len(raw_bytes),
        "storage_provider": storage_provider,
        "storage_key": storage_key,
        "status": "uploaded",
        "owner_id": current_user["id"],
        "created_at": now,
    }
    res = await db.documents.insert_one(doc)
    doc["_id"] = res.inserted_id
    return serialize_document(doc)


@router.get("", response_model=list[DocumentOut])
async def list_documents(current_user: dict = Depends(get_current_user)):
    db = get_db()
    cursor = db.documents.find({"owner_id": current_user["id"]}).sort(
        "created_at", -1
    )
    docs = await cursor.to_list(length=100)
    return [serialize_document(d) for d in docs]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_db()
    oid = parse_object_id(document_id)
    doc = await db.documents.find_one_and_delete(
        {"_id": oid, "owner_id": current_user["id"]}
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    storage_key = doc.get("storage_key") or doc.get("stored_name")
    if isinstance(storage_key, str) and storage_key:
        delete_local_document(current_user["id"], storage_key)
