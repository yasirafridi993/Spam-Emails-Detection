"""FastAPI application: API routers plus the vanilla-JS frontend served from app/static."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import model
from .config import STATIC_DIR, get_settings
from .db import init_db
from .gmail_service import GmailError
from .routers import gmail, predict, settings, stats

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("spamguard")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create tables and load (or retrain) the model once at startup."""
    init_db()
    model.load_model()
    yield


app = FastAPI(title="SpamGuard", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Add conservative security headers to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


def _error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message, **extra})


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Clean JSON for HTTP errors (including 404s)."""
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return _error(exc.status_code, message)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Readable message for invalid request bodies."""
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(p) for p in first.get("loc", []) if p != "body")
    msg = str(first.get("msg", "Invalid request")).removeprefix("Value error, ")
    return _error(422, f"{field}: {msg}" if field else msg)


@app.exception_handler(GmailError)
async def gmail_error(_: Request, exc: GmailError) -> JSONResponse:
    """Surface Gmail failures as JSON."""
    return _error(exc.status_code, str(exc))


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception) -> JSONResponse:
    """Log and hide internals for unexpected errors."""
    logger.exception("Unhandled error: %s", exc)
    return _error(500, "Internal server error.")


app.include_router(predict.router)
app.include_router(gmail.router)
app.include_router(stats.router)
app.include_router(settings.router)


@app.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


# Static mounts go last so API routes take precedence. "/" serves index.html.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="root")
