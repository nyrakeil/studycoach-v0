from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes_attempts import router as attempts_router
from app.routes_coach import router as coach_router
from app.routes_demo import router as demo_router

app = FastAPI(title="Study Coach API", version="0.3.1")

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


@app.get("/")
def root():
    return {"service": "studycoach-api", "version": "0.3.1"}


@app.get("/health")
def health():
    # Keep this stable and boring for demo reliability
    return {"ok": True, "phase": "A"}
