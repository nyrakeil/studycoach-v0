from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes_attempts import router as attempts_router

app = FastAPI(title="Study Coach API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(attempts_router)

@app.get("/health")
def health():
    return {"ok": True, "service": "studycoach-api", "phase": 2}


'''
SUPABASE_URL= https://vvlvvibfwtohfklggzkq.supabase.co
SUPABASE_ANON_KEY= sb_publishable_MIzmHKhbdDcTBAKPEh7nlg_Mf8MtjrH

'''