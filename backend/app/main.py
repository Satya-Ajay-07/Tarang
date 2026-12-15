import uuid
import time
import logging
import secrets
from contextlib import asynccontextmanager
from typing import Optional
from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.core.config import settings
from app.core.database import engine
from app.core.redis import close_redis_pool, get_redis_client
from app.core.logging import setup_logging
from app.core.exceptions import TarangException
from app.api.v1.router import api_router
from app.api.v1.endpoints.ws import router as ws_router
from app.services.connection import manager

# Setup structured logging
setup_logging()
logger = logging.getLogger("tarang")

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        try:
            await manager.shutdown()
        finally:
            close_redis_pool()

# ── NOTE ────────────────────────────────────────────────────────────────────
# Database schema is managed by Alembic migrations.
# Run `alembic upgrade head` before starting the server.
# Never use Base.metadata.create_all() in production.
# ────────────────────────────────────────────────────────────────────────────

# Initialize FastAPI App
app = FastAPI(
    title="Tarang API",
    description="The complete backend API for Tarang - Every Voice Creates a Wave",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENV != "production" else None,
    redoc_url="/redoc" if settings.ENV != "production" else None,
)

@app.get("/env-check")
def env_check():
    return {
        "env": settings.ENV
    }

@app.get("/diagnostics/connectivity", tags=["diagnostics"])
def check_service_connectivity(
    diagnostic_secret: Optional[str] = Header(default=None, alias="X-Diagnostic-Secret"),
):
    configured_secret = settings.DIAGNOSTIC_SECRET
    if not configured_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Diagnostics unavailable",
        )
    if not diagnostic_secret or not secrets.compare_digest(
        diagnostic_secret.encode("utf-8"),
        configured_secret.encode("utf-8"),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
        )

    postgres_status = "failure"
    try:
        with engine.connect() as connection:
            if connection.execute(text("SELECT 1")).scalar_one() == 1:
                postgres_status = "success"
    except Exception:
        pass

    redis_status = "failure"
    redis_client = None
    try:
        redis_client = get_redis_client()
        if redis_client.ping():
            redis_status = "success"
    except Exception:
        pass
    finally:
        if redis_client is not None:
            try:
                redis_client.close()
            except Exception:
                redis_status = "failure"

    return {
        "postgresql": postgres_status,
        "redis": redis_status,
    }

# Keep the existing frontend origins and common local development origins.
cors_origins = [
    "https://tarang-git-main-satya-ajay-07s-projects.vercel.app",
    "https://tarangnetwork.vercel.app",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    *settings.allowed_origins_list,
]
cors_origins = list(dict.fromkeys(cors_origins))

# Request tracking and timing middleware
@app.middleware("http")
async def add_process_time_and_request_id(request: Request, call_next):
    request_id = str(uuid.uuid4())
    # Save request_id to local context thread or inject into log filters
    # For simplicity, pass it in headers
    start_time = time.time()
    
    # Store request id on request state
    request.state.request_id = request_id
    
    try:
        response = await call_next(request)
    except Exception as exc:
        # Handle inside the middleware stack so outer CORSMiddleware still
        # attaches CORS headers to 500 error responses for allowed origins.
        response = await general_exception_handler(request, exc)
    
    process_time = time.time() - start_time
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time"] = f"{process_time:.4f}s"
    
    # ── Security Headers ─────────────────────────────────────────────────────
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    
    # Content Security Policy (strict settings suitable for an API backend)
    if settings.ENV == "production":
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; sandbox"
        )
    # HSTS (Strict-Transport-Security) only active in production
    if settings.ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
    
    logger.info(
        f"{request.method} {request.url.path} Completed in {process_time:.4f}s with status {response.status_code}"
    )
    return response


# Register CORSMiddleware after HTTP middleware so it wraps all responses, including 500s.
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Exception handling middlewares
@app.exception_handler(TarangException)
async def tarang_exception_handler(request: Request, exc: TarangException):
    error_content = {
        "code": exc.code,
        "message": exc.detail
    }
    if hasattr(exc, "extra") and exc.extra:
        error_content.update(exc.extra)
        
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": error_content
        }
    )
@app.get("/cors-test")
def cors_test():
    return {
        "origins": cors_origins,
        "raw": settings.ALLOWED_ORIGINS,
    }

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.exception("An unhandled exception occurred")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please contact support."
            }
        }
    )

# Health Check API
@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def root():
    return {
        "status": "ok",
        "service": "Tarang API",
        "health": "/health",
    }


@app.get("/health", tags=["health"])
def health_check():
    return {
        "status": "healthy",
        "timestamp": time.time(),
        "version": "1.0.0"
    }

# Include API Routers
app.include_router(api_router, prefix="/api/v1")

# WebSocket endpoint (mounted separately to support ws:// protocol)
app.include_router(ws_router, prefix="/api/v1")
