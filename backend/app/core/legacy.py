# Owner: A
"""
Identity for the v0 legacy routes (C1 remediation, D-040).

Every v0 route now requires a verified Supabase token (`get_current_user`); the
user comes from the token only. The old `user_id` body/query field is still
accepted so the deployed v0 frontend keeps working, but it is only checked:
- missing or empty  -> the token's user
- not a UUID        -> 400 (unchanged v0 behaviour)
- another user's ID -> 403; the request never reads or writes that user's data.
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import HTTPException

from app.core.auth import CurrentUser

MISMATCH = "user_id does not match the signed-in user"


def legacy_user_id(claimed: Optional[str], user: CurrentUser) -> uuid.UUID:
    if claimed is None or not str(claimed).strip():
        return user.user_id
    try:
        cid = uuid.UUID(str(claimed))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=400, detail="user_id must be a valid UUID")
    if cid != user.user_id:
        raise HTTPException(status_code=403, detail=MISMATCH)
    return user.user_id
