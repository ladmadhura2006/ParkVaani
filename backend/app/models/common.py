from bson import ObjectId
from fastapi import HTTPException, status


def parse_object_id(raw_id: str) -> ObjectId:
    """Validate and convert a string ID into a BSON ObjectId."""
    if not ObjectId.is_valid(raw_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid resource ID format.",
        )
    return ObjectId(raw_id)
