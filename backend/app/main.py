"""FastAPI uygulaması.

Çalıştırma (geliştirme):  uvicorn app.main:app --reload --port 8000
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import auth, catalog, ops
from .config import get_settings
from .db import SessionLocal, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")



@asynccontextmanager
async def lifespan(_app):
    if get_settings().env != "test":
        init_db()
    yield


app = FastAPI(title="Moda Yakamoz × Dolap Entegrasyon", version="0.1.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(ops.router)


@app.get("/api/health")
def health():
    """İzleme (uptime) servisleri için sağlık ucu."""
    try:
        s = SessionLocal()
        s.execute(text("SELECT 1"))
        s.close()
        return {"status": "ok"}
    except Exception as e:  # pragma: no cover
        return JSONResponse({"status": "db_error", "detail": str(e)[:200]}, status_code=503)


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp
