"""Keep the local engine reachable only from this computer's own app pages."""

from __future__ import annotations

import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

LOOPBACK_ORIGIN_REGEX = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"
_LOOPBACK_ORIGIN_RE = re.compile(LOOPBACK_ORIGIN_REGEX)
_READ_METHODS = {"GET", "HEAD", "OPTIONS"}


def harden_for_loopback(app: FastAPI) -> FastAPI:
    """Refuse foreign Host headers (DNS rebinding) and writes from other web origins."""

    @app.middleware("http")
    async def reject_cross_site_writes(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in _READ_METHODS and origin and not _LOOPBACK_ORIGIN_RE.fullmatch(origin):
            return JSONResponse(status_code=403, content={"detail": "Cross-site requests are not allowed."})
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    return app
