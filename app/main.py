from collections.abc import Callable
from concurrent.futures import Future
import logging
from pathlib import Path
import platform
from threading import Lock
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import linux
from .core import Component, Metric, Settings, Snapshot, component, snapshot
from .demo import demo
from .integrations import optional_integration

Group = Literal["overview", "activity", "hardware", "services", "processes", "smart", "docker"]
LOGGER = logging.getLogger(__name__)
STATIC = Path(__file__).with_name("static")


def real(group: str, settings: Settings) -> list[Component]:
    if platform.system() != "Linux":
        return [component(group, group, "Sistema", availability="unavailable",
            reason="El modo real requiere Linux")]
    if group == "overview":
        items = linux.overview()
        for item in items:
            if item.key.startswith("thermal:") and not any(
                field.key == "high" and field.value is not None for field in item.metrics
            ):
                item.metrics.append(Metric(key="app_high", label="Límite definido por la aplicación",
                                           value=settings.temp_warn, unit="°C"))
        return items
    if group == "hardware":
        return [
            *linux.safe("processor", "Procesador", "Linux", linux.cpu_info),
            *linux.safe("disks", "Discos físicos", "sysfs", linux.disk_inventory),
            *linux.safe("power", "Alimentación", "sysfs", linux.power),
        ]
    if group == "activity":
        return linux.safe("activity", "Actividad", "psutil", linux.activity)
    if group == "services":
        return linux.services(settings)
    if group == "processes":
        return linux.safe("processes", "Procesos", "psutil", linux.processes)
    return optional_integration(group, settings.smart_helper if group == "smart" else settings.docker_helper)


def create_app(settings: Settings | None = None,
               provider: Callable[[str, Settings], list[Component]] | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    provider = provider or (demo if settings.mode == "demo" else real)
    pending: dict[str, Future[Snapshot]] = {}
    lock = Lock()
    app = FastAPI(title="Health-HomeLab", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/availability")
    def availability() -> dict[str, str]:
        return {"status": "available", "mode": settings.mode}

    @app.get("/api/{group}", response_model=Snapshot)
    def read_group(group: Group) -> Snapshot:
        with lock:
            current = pending.get(group)
            owner = current is None
            if current is None:
                current = Future()
                pending[group] = current
        if not owner:
            return current.result()
        try:
            try:
                result = snapshot(settings, group, provider(group, settings))
            except Exception as exc:
                LOGGER.warning("Collector %s failed (%s)", group, type(exc).__name__)
                result = snapshot(settings, group, [component(
                    group, group, "Colector", availability="unavailable", reason="La consulta no pudo completarse"
                )])
            current.set_result(result)
            return result
        finally:
            with lock:
                pending.pop(group, None)
                if not current.done():
                    current.cancel()

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
