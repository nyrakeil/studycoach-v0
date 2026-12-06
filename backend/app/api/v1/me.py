# Owner: A
"""GET /api/v1/me (API_CONTRACTS §3.1): the frontend's auth check."""
from fastapi import APIRouter, Depends

from app.core.auth import CurrentUser, get_current_user

router = APIRouter(prefix="/api/v1", tags=["v1: identity"])


@router.get("/me", response_model=CurrentUser)
def me(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    return user
