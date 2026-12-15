"""Entrypoint for the free host (one container): the static page, POST /api/diff, POST /api/ask and health.
Live Q&A needs a model key and the VersionQA slice (VQS_SLICE); it runs version-scoped retrieval whose scope is read from HydraDB once
SelfGraph has loaded the version graph (see vqs_live.py). Without both, /api/ask answers 503 and the page falls back to its recorded answers.
/readyz is true only when Q&A is configured, so "ready" means a question can be answered.

    python -m proveit.live            # PORT (default 8000), DEMO_WEB_ORIGIN (CORS), VQS_SLICE, PROVEIT_AZURE_*"""
import asyncio
import logging
import os
import socket
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import JSONResponse

from .app import RateLimit, Service, create_app
from .review_trace import ReviewTrace

log = logging.getLogger(__name__)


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


def vqs_service() -> Service | None:
    """Live Q&A over the VersionQA slice, only if the slice file and the model key are both present."""
    path = os.environ.get("VQS_SLICE", "")
    if not path or not os.environ.get("PROVEIT_AZURE_API_KEY") or not Path(path).exists():
        return None
    import json
    import tempfile

    from .gateway import Gateway, Ledger, make_provider
    from .vqs_live import build_service, load_examples, load_slice

    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    reader_spec = os.environ.get("PROVEIT_READER", "azure:gpt-5.4-mini-assistant-dev")
    embed_spec = os.environ.get("PROVEIT_EMBEDDER", "azure:text-embedding-3-small")
    work = Path(tempfile.mkdtemp(prefix="hopgraph-"))
    gw = Gateway(cache_dir=work / "cache", ledger=Ledger(work / "ledger.sqlite"), run_id="live", mode="live",
                 cap_usd=float(os.environ.get("VQS_CAP_USD", "2.0")), concurrency=4, max_retries=0,
                 record_error_detail=False)
    rows, vec = load_slice(path)
    examples = load_examples(path)
    return build_service(rows, vec, gw, embedder=make_provider(embed_spec, prices, timeout=20),
                         reader=make_provider(reader_spec, prices, timeout=25), examples=examples)


def build_app(hydra_ready: Callable[[], Awaitable[bool]] | None = None):
    svc = vqs_service() or Service(_Off(), _Off(), None, reader=None, corpus={}, examples=[], backend="none")
    if hydra_ready is None:
        async def hydra_ready() -> bool:  # noqa: F811 - readiness is "Q&A is loaded", not "a port is open"
            return svc.backend == "vqs"
    origin = os.environ.get("DEMO_WEB_ORIGIN", "").strip()
    app = create_app(svc, rate_per_min=int(os.environ.get("RATE_PER_MIN", "10")), cors_origins=(origin,) if origin else (),
                     ready=hydra_ready)
    uri = os.environ.get("HYDRA_URI")
    token = os.environ.get("PROVEIT_HYDRA_TOKEN")
    if svc.backend == "vqs" and uri and token:
        from .vqs_live import attach_hydra

        async def load_scope_graph():
            app.state.scope_load = asyncio.create_task(attach_hydra(svc.scope_switch, svc.scope_rows, uri, token, svc.scope_store))
        app.router.on_startup.append(load_scope_graph)
    trace = ReviewTrace(uri, token) if uri and token else None
    trace_rate = RateLimit(int(os.environ.get("RATE_PER_MIN", "10")))

    @app.get("/api/upgrade-trace/{finding_id}")
    async def upgrade_trace(finding_id: str, request: Request):
        headers = {"Cache-Control": "no-store"}
        if not trace_rate.allow(request.client.host if request.client else "?"):
            return JSONResponse({"detail": "Trace request limit reached."}, status_code=429, headers=headers)
        if trace is not None:
            try:
                return JSONResponse(await trace.read(finding_id), headers=headers)
            except KeyError:
                return JSONResponse({"detail": "Finding outside the live trace."}, status_code=404, headers=headers)
            except Exception as error:  # Keep the recorded review usable during store errors.
                log.warning("upgrade_trace_unavailable error_type=%s", type(error).__name__)
        return JSONResponse({"detail": "Live graph trace unavailable."}, status_code=503, headers=headers)

    analyze_rate = RateLimit(int(os.environ.get("UPGRADE_RATE_PER_MIN", "3")))
    analyze_gate = asyncio.Semaphore(1)  # one analysis at a time: a repo tarball is held in memory and the host has 512 MiB
    upgrade_http = None

    @app.post("/api/upgrade/analyze")
    async def upgrade_analyze(request: Request):
        nonlocal upgrade_http
        from .upgrade import analyze as ua
        from .upgrade.http import Http
        headers = {"Cache-Control": "no-store"}
        if not analyze_rate.allow(request.client.host if request.client else "?"):
            return JSONResponse({"detail": "Too many checks; wait a minute."}, status_code=429, headers=headers)
        try:
            url = str((await request.json()).get("url", ""))[:300]
            ua.parse(url)
        except ua.Rejected as e:
            return JSONResponse({"detail": str(e)}, status_code=400, headers=headers)
        except Exception:  # noqa: BLE001 - malformed body
            return JSONResponse({"detail": "Send JSON like {\"url\": \"https://github.com/owner/repo/pull/1\"}."}, status_code=400, headers=headers)
        if analyze_gate.locked():
            return JSONResponse({"detail": "Another check is running; try again in a few seconds."}, status_code=503, headers=headers)
        await analyze_gate.acquire()
        upgrade_http = upgrade_http or Http(None)  # no disk cache on the host; token from GITHUB_TOKEN if the operator set one
        job = asyncio.ensure_future(asyncio.to_thread(ua.analyze, url, upgrade_http))
        job.add_done_callback(lambda _: analyze_gate.release())  # a timed-out thread keeps running, so the gate opens only when it ends
        try:
            result = await asyncio.wait_for(asyncio.shield(job), timeout=90)
        except ua.Rejected as e:
            return JSONResponse({"detail": str(e)}, status_code=422, headers=headers)
        except asyncio.TimeoutError:
            return JSONResponse({"detail": "The check took too long (over 90 s)."}, status_code=504, headers=headers)
        except Exception as error:  # noqa: BLE001
            log.warning("upgrade_analyze_failed error_type=%s", type(error).__name__)
            return JSONResponse({"detail": "The check failed."}, status_code=500, headers=headers)
        return JSONResponse(result, headers=headers)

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
