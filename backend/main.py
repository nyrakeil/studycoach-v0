from fastapi import FastAPI

app = FastAPI(title="Study Coach API", version="0.0.1")

@app.get("/health")
def health():
    return {"ok": True, "service": "studycoach-api"}
