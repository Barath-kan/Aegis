import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.limiter import limiter
from app.core.logging import request_id_var, setup_logging

logger = logging.getLogger("aegis")

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class HardeningMiddleware(BaseHTTPMiddleware):
    """One pass: request-ID correlation, CSRF origin check, security headers.

    Origin check: browsers always send Origin on cross-origin unsafe requests;
    an Origin outside the allowlist is rejected. Absent Origin (curl, tests,
    server-to-server) passes — cookie auth is additionally protected by
    SameSite=Lax, so this is defense-in-depth, not the only wall.
    """

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        try:
            if request.method in _UNSAFE_METHODS:
                origin = request.headers.get("origin")
                if origin and origin not in settings.cors_origin_list:
                    return JSONResponse(
                        status_code=403, content={"detail": "Origin not allowed"}
                    )

            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Content-Security-Policy"] = "default-src 'none'"
            if request.url.path.startswith(settings.API_V1_PREFIX):
                response.headers.setdefault("Cache-Control", "no-store")
            return response
        finally:
            request_id_var.reset(token)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.LOG_LEVEL)
    if settings.ENV != "test":  # tests own their schema and fakes
        if settings.ENV == "dev":
            # Dev convenience only. Real deployments run `alembic upgrade head`
            # (the Docker entrypoint does this before starting uvicorn).
            import app.models  # noqa: F401  registers models on Base.metadata
            from app.db.base import Base
            from app.db.session import engine

            Base.metadata.create_all(bind=engine)

        from app.services.vector_store import ensure_collection, get_embedder

        ensure_collection()
        # Warm the embedding model at boot, not on the first user's request.
        await run_in_threadpool(get_embedder)

        if settings.ENV == "production" and settings.TRUST_LOOPBACK_COOKIE:
            logger.warning(
                "TRUST_LOOPBACK_COOKIE is enabled: session cookies are being "
                "sent without the Secure flag for loopback origins %s. This is "
                "only safe while Aegis is reachable solely from this machine.",
                settings.cors_origin_list,
            )

        if settings.ALLOW_EXTERNAL_LLM and not settings._llm_is_local:
            # The privacy escape hatch must never be quiet: anyone reading the
            # logs should see that memories are leaving the pod.
            logger.warning(
                "PRIVACY: ALLOW_EXTERNAL_LLM is enabled and LLM_BASE_URL=%s is "
                "outside the pod. Memory text WILL be sent to a third party on "
                "every chat request. Unset ALLOW_EXTERNAL_LLM to restore the "
                "data-sovereignty guarantee.",
                settings.LLM_BASE_URL,
            )

        logger.info("startup complete (env=%s)", settings.ENV)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    lifespan=lifespan,
    # No API surface disclosure in production.
    docs_url="/docs" if settings.ENV != "production" else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.ENV != "production" else None,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(HardeningMiddleware)
# Added last => runs first: CORS must wrap everything (incl. 403/429 bodies).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
