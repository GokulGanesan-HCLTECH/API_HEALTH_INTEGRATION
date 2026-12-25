import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from .engine import HealthEngine
from .loader import load

DATA_DIR = os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data")

@asynccontextmanager
async def lifespan(app):
    app.state.engine = HealthEngine(*load(DATA_DIR))  # fails fast on bad seed data
    yield

app = FastAPI(title="Integration Health", lifespan=lifespan)

PAGE = Path(__file__).resolve().parent.parent / "static" / "index.html"

@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(PAGE)

@app.post("/api/refresh")
def refresh(request: Request):
    try:
        request.app.state.engine = HealthEngine(*load(DATA_DIR))  # swap only if loading succeeds
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(500, f"Reload failed: {exc}")
    return {"ok": True}

@app.get("/api/overview")
def overview(request: Request):
    return request.app.state.engine.overview()

@app.get("/api/integrations/{iid}/details")
def details(iid: str, request: Request):
    result = request.app.state.engine.details(iid)
    if result is None:
        raise HTTPException(404, f"Unknown integration '{iid}'")
    return result
