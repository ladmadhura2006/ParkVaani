from contextlib import asynccontextmanager
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.db.database import init_db
from app.routers.parkvaani import router as parkvaani_router


# --- Lightweight in-memory rate limiter (per client IP) ---------------------
_RATE_LIMIT = 120  # requests
_RATE_WINDOW = 60  # seconds
_rate_buckets: dict[str, list[float]] = {}


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Only throttle mutating API calls; leave reads and health checks alone.
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api"):
            # Use the direct peer address only. Never trust X-Forwarded-* headers,
            # which can be spoofed by clients to bypass per-IP rate limiting.
            client = request.client.host if request.client else "unknown"
            now = time.time()
            bucket = _rate_buckets.setdefault(client, [])
            # Drop timestamps outside the window.
            cutoff = now - _RATE_WINDOW
            while bucket and bucket[0] < cutoff:
                bucket.pop(0)
            if len(bucket) >= _RATE_LIMIT:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Please slow down."},
                )
            bucket.append(now)
        return await call_next(request)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(reset=False)
    yield


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN, "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(parkvaani_router)


@app.exception_handler(Exception)
async def _generic_exception_handler(request: Request, exc: Exception):
    # Avoid leaking internal details in error responses.
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})
