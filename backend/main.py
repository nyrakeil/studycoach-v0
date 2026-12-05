# backend/main.py

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.routes_attempts import router as attempts_router
from app.routes_coach import router as coach_router
from app.routes_demo import router as demo_router
from app.routes_orchestrate import router as orchestrate_router
from app.routes_me import router as me_router


app = FastAPI(title="Study Coach API", version="0.6.0")

logger = logging.getLogger("studycoach")


# A-003: errors never return exception text, SQL or model output to the client.
@app.exception_handler(SQLAlchemyError)
async def _db_error(request: Request, exc: SQLAlchemyError):
    logger.error("database error on %s %s: %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.exception_handler(Exception)
async def _unhandled_error(request: Request, exc: Exception):
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(attempts_router)
app.include_router(coach_router)
app.include_router(demo_router)
app.include_router(orchestrate_router)
app.include_router(me_router)

# --- learning engine routers (B) ---
from app.knowledge.api import router as knowledge_router  # noqa: E402
from app.learning.api import router as learning_router  # noqa: E402

app.include_router(knowledge_router)
app.include_router(learning_router)
# --- end learning engine routers (B) ---


@app.get("/")
def root():
    return {"service": "studycoach-api", "version": "0.6.0"}


@app.get("/health")
def health():
    return {
        "ok": True,
        "phase": "C",
        "orchestrator_audit": True,
        "lite_mode": True,
        "exam_context_light": True,
    }
