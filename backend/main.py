# backend/main.py

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes_attempts import router as attempts_router
from app.routes_coach import router as coach_router
from app.routes_demo import router as demo_router
from app.routes_orchestrate import router as orchestrate_router
from app.routes_me import router as me_router


app = FastAPI(title="Study Coach API", version="0.6.0")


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
