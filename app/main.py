import asyncio
import logging
import os
import secrets
import socket
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .metrics import Sampler, cgroup_directory

VERSION = "1.0.0"
STATIC = Path(__file__).with_name("static")
LOCAL_ORIGINS = {"http://localhost:8080", "http://127.0.0.1:8080"}
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app):
    state = app.state
    state.started = time.monotonic()
    state.instance_id = str(uuid4())
    state.simulation_enabled = os.getenv("ENABLE_CRASH_SIMULATION", "").lower() == "true"
    state.crash_token = secrets.token_urlsafe(32)
    state.crash_pending = False
    sampler = Sampler(await asyncio.to_thread(cgroup_directory))
    state.snapshot = await asyncio.to_thread(sampler.sample)

    async def collect():
        while True:
            await asyncio.sleep(5)
            state.snapshot = await asyncio.to_thread(sampler.sample)

    task = asyncio.create_task(collect())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="NodePulse", version=VERSION, lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
async def dashboard():
    return FileResponse(STATIC / "index.html")


@app.get("/admin")
async def admin():
    return FileResponse(STATIC / "admin.html", headers={
        "Cache-Control": "no-store",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    })


@app.get("/health")
async def health(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


@app.get("/api/info")
async def info(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {
        "instance_id": app.state.instance_id,
        "hostname": socket.gethostname(),
        "version": VERSION,
        "uptime_seconds": int(time.monotonic() - app.state.started),
    }


@app.get("/api/metrics")
async def metrics(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return app.state.snapshot


def require_local_origin(request):
    expected_origin = "http://" + request.headers.get("host", "")
    if expected_origin not in LOCAL_ORIGINS:
        raise HTTPException(403, "Loopback origin required")
    return expected_origin


@app.get("/api/admin/config")
async def admin_config(request: Request, response: Response):
    origin = require_local_origin(request)
    if request.headers.get("origin", origin) != origin:
        raise HTTPException(403, "Same origin required")
    response.headers["Cache-Control"] = "no-store"
    return {
        "enabled": app.state.simulation_enabled,
        "csrf_token": app.state.crash_token if app.state.simulation_enabled else None,
        "instance_id": app.state.instance_id,
    }


def terminate_for_simulation():
    log.warning("Controlled crash simulation terminating instance %s", app.state.instance_id)
    os._exit(1)


@app.post("/api/admin/crash", status_code=202)
async def crash(request: Request):
    if not app.state.simulation_enabled:
        raise HTTPException(404)
    expected_origin = require_local_origin(request)
    token = request.headers.get("x-csrf-token", "").encode()
    if (request.headers.get("origin") != expected_origin
            or not secrets.compare_digest(token, app.state.crash_token.encode())):
        raise HTTPException(403, "Invalid origin or CSRF token")
    if app.state.crash_pending:
        raise HTTPException(409, "Crash already scheduled")
    app.state.crash_pending = True
    asyncio.get_running_loop().call_later(0.25, terminate_for_simulation)
    return {"status": "scheduled", "instance_id": app.state.instance_id}
