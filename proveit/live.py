"""Entrypoint for the free host (one container): the static page, POST /api/diff and health. Q&A over a graph needs a
model and a loaded HydraDB slice; until those are configured /api/ask answers 503 and the page falls back to its recorded
answers, so the host can never serve a half-working Q&A.

    python -m proveit.live            # PORT (default 8000), DEMO_WEB_ORIGIN (CORS), HYDRA_URI + PROVEIT_HYDRA_TOKEN"""
import os
import socket
from typing import Awaitable, Callable
from urllib.parse import urlparse

from .app import Service, create_app


class _Off:
    async def retrieve(self, question, budget):
        raise RuntimeError("live Q&A is not configured on this host")


async def _hydra_up() -> bool:
    u = urlparse(os.environ.get("HYDRA_URI", "bolt://127.0.0.1:7687"))
    try:
        with socket.create_connection((u.hostname or "127.0.0.1", u.port or 7687), timeout=1):
            return True
    except OSError:
        return False


def build_app(hydra_ready: Callable[[], Awaitable[bool]] = _hydra_up):
    svc = Service(_Off(), _Off(), None, reader=None, corpus={}, examples=[], backend="none")
    origin = os.environ.get("DEMO_WEB_ORIGIN", "").strip()
    app = create_app(svc, rate_per_min=int(os.environ.get("RATE_PER_MIN", "10")), cors_origins=(origin,) if origin else (),
                     ready=hydra_ready)

    @app.middleware("http")
    async def client_ip_from_proxy(request, call_next):
        # The proxy appends the address it saw to the right of X-Forwarded-For; anything to the left is client-supplied.
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if forwarded:
            request.scope["client"] = (forwarded, 0)
        return await call_next(request)

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(build_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), log_level="warning")
