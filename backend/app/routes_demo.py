from fastapi import APIRouter
from app.config import get_settings

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("/user")
def get_demo_user():
    """
    Returns a ready-to-copy demo user_id for Swagger testing.
    Set DEMO_USER_ID in Render env vars (and local .env) to use this.
    """
    settings = get_settings()
    return {
        "demo_user_id": settings.demo_user_id,
        "note": "Set DEMO_USER_ID in environment variables for instant testing."
    }
