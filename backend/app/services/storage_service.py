from pathlib import Path
import re
import uuid

from app.core.config import settings


def sanitize_filename(raw_name: str) -> str:
    """Strip directory paths and replace unsafe characters in an upload filename."""
    base = Path(raw_name).name
    return re.sub(r"[^A-Za-z0-9._-]", "_", base)[:100] or "document"


def save_local_document(
    owner_id: str,
    safe_name: str,
    raw_bytes: bytes,
) -> tuple[str, str]:
    """Persist uploaded bytes under uploads/<owner_id>/<uuid>_<safe_name>.

    Returns (storage_provider, storage_key). Can be swapped for GCS on Day 3
    without changing the documents router contract.
    """
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    owner_dir = (upload_root / owner_id).resolve()
    if not owner_dir.is_relative_to(upload_root):
        raise ValueError("Invalid owner storage path.")

    owner_dir.mkdir(parents=True, exist_ok=True)
    storage_filename = f"{uuid.uuid4().hex}_{safe_name}"
    target_path = (owner_dir / storage_filename).resolve()
    if not target_path.is_relative_to(owner_dir):
        raise ValueError("Invalid target file path.")

    target_path.write_bytes(raw_bytes)
    return "local_disk", str(target_path)


def delete_local_document(owner_id: str, storage_key: str) -> None:
    """Delete a locally stored file if it resides safely inside the user's upload dir."""
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    owner_dir = (upload_root / owner_id).resolve()
    candidate = Path(storage_key)
    target = (
        candidate.resolve()
        if candidate.is_absolute()
        else (owner_dir / candidate.name).resolve()
    )
    if target.is_relative_to(owner_dir):
        target.unlink(missing_ok=True)
