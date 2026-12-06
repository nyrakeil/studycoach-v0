# backend/main.py

from fastapi import FastAPI

from app.api.v1.me import router as v1_me_router
from app.api.v1.traces import router as v1_traces_router
from app.api.v1.profile import router as v1_profile_router
from app.api.v1.learn import router as v1_learn_router
from app.config import get_settings
from app.core.config_check import check_production_config
from app.core.cors import add_cors
from app.core.errors import register_error_handlers
from app.core.request_id import RequestIDMiddleware
from app.routes_attempts import router as attempts_router
from app.routes_coach import router as coach_router
from app.routes_orchestrate import router as orchestrate_router
from app.routes_me import router as me_router


# Fail fast on a misconfigured production deploy (M7, D-042). No-op outside production.
check_production_config(get_settings())

app = FastAPI(title="Study Coach API", version="0.7.0")

# Errors: v1 envelope + v0 {"detail"} shapes, never internal text (A-003, A-018).
register_error_handlers(app)

# CORS allowlist from CORS_ALLOWED_ORIGINS / CORS_ALLOWED_ORIGIN_REGEX (A-013).
add_cors(app)
# Added last = outermost: every response (incl. CORS preflight) gets X-Request-ID.
app.add_middleware(RequestIDMiddleware)

# --- v0 legacy routers (A) ---
app.include_router(attempts_router)
app.include_router(coach_router)
app.include_router(orchestrate_router)
app.include_router(me_router)

# --- v1 intelligence engine routers (A) ---
app.include_router(v1_me_router)
app.include_router(v1_traces_router)
app.include_router(v1_profile_router)
app.include_router(v1_learn_router)

# --- learning engine routers (B) ---
from app.knowledge.api import router as knowledge_router  # noqa: E402
from app.learning.api import router as learning_router  # noqa: E402

app.include_router(knowledge_router)
app.include_router(learning_router)
# --- end learning engine routers (B) ---


@app.get("/")
def root():
    return {"service": "studycoach-api", "version": "0.7.0"}


@app.get("/health")
def health():
    return {
        "ok": True,
        "phase": "C",
        "orchestrator_audit": True,
        "lite_mode": True,
        "exam_context_light": True,
    }
