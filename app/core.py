from dataclasses import dataclass
from datetime import datetime, timezone
import math
import os
import re
from typing import Literal, Any

from pydantic import BaseModel, Field

Mode = Literal["demo", "real"]
GROUPS = ("overview", "activity", "hardware", "services", "processes", "smart", "docker")
Status = Literal["normal", "warning", "critical", "unavailable", "unknown", "stale"]


@dataclass(frozen=True)
class Settings:
    mode: Mode
    scenario: str = "warning"
    services: tuple[str, ...] = ("ssh.service", "docker.service", "cloudflared.service")
    cpu_warn: float = 90
    memory_warn: float = 10
    swap_warn: float = 80
    disk_warn: float = 90
    temp_warn: float = 80
    battery_warn: float = 60
    smart_helper: bool = False
    docker_helper: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.getenv("MONITOR_MODE")
        if mode not in ("demo", "real"):
            raise ValueError("Set MONITOR_MODE to demo or real")
        scenario = os.getenv("MONITOR_SCENARIO", "warning")
        if scenario not in ("normal", "warning", "critical", "unavailable"):
            raise ValueError("Invalid MONITOR_SCENARIO")
        services = tuple(
            item.strip() for item in os.getenv(
                "MONITOR_SERVICES", ",".join(cls.services)
            ).split(",") if item.strip()
        )
        if len(services) > 16 or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,110}\.service", s) for s in services
        ):
            raise ValueError("Invalid MONITOR_SERVICES")
        options = {}
        for name in ("cpu", "memory", "swap", "disk", "temp", "battery"):
            field = f"{name}_warn"
            value = float(os.getenv(f"MONITOR_{field.upper()}", str(getattr(cls, field))))
            if not math.isfinite(value) or not 0 <= value <= (150 if name == "temp" else 100):
                raise ValueError(f"Invalid MONITOR_{field.upper()}")
            options[field] = value
        for field in ("smart_helper", "docker_helper"):
            value = os.getenv(f"MONITOR_{field.upper()}", "0")
            if value not in ("0", "1"):
                raise ValueError(f"Invalid MONITOR_{field.upper()}")
            options[field] = value == "1"
        return cls(mode, scenario, services, **options)


class Metric(BaseModel):
    key: str
    label: str
    value: str | int | float | bool | None = None
    unit: str | None = None


class Component(BaseModel):
    key: str
    title: str
    source: str
    availability: Status = "normal"
    reason: str | None = None
    metrics: list[Metric] = Field(default_factory=list)


class Finding(BaseModel):
    component: str
    status: Literal["warning", "critical"]
    message: str
    evidence: list[str]


class Snapshot(BaseModel):
    mode: Mode
    group: str
    captured_at: datetime
    components: list[Component]
    findings: list[Finding]
    health: Literal["normal", "warning", "critical", "unknown"]
    limited: bool


def component(
    key: str, title: str, source: str, *fields: tuple[str, str, Any, str | None],
    availability: Status = "normal", reason: str | None = None,
) -> Component:
    return Component(
        key=key, title=title, source=source, availability=availability, reason=reason,
        metrics=[Metric(key=k, label=l, value=v, unit=u) for k, l, v, u in fields],
    )


def evaluate(components: list[Component], settings: Settings) -> list[Finding]:
    findings = []
    for item in components:
        values = {metric.key: metric.value for metric in item.metrics}

        def add(message: str, *evidence: str, critical: bool = False) -> None:
            findings.append(Finding(
                component=item.key, status="critical" if critical else "warning",
                message=f"{item.title} · {message}",
                evidence=list(evidence),
            ))

        def compare(key: str, threshold: float, *, below: bool = False) -> bool:
            value = values.get(key)
            return type(value) in (int, float) and (value <= threshold if below else value >= threshold)

        if item.key == "cpu" and compare("usage", settings.cpu_warn):
            add("Uso alto en la última muestra", "usage")
        if item.key == "memory" and compare("available_percent", settings.memory_warn, below=True):
            add("Poca RAM disponible", "available_percent")
        if item.key == "swap" and compare("usage", settings.swap_warn):
            add("Uso elevado de intercambio", "usage")
        if item.key.startswith("mount:") and compare("usage", settings.disk_warn):
            add("Poco espacio disponible", "usage")
        if item.key.startswith("thermal:"):
            high = values.get("high")
            critical = values.get("critical")
            if type(critical) in (int, float) and compare("temperature", critical):
                add("Temperatura crítica", "temperature", critical=True)
            elif compare("temperature", high if type(high) in (int, float) else settings.temp_warn):
                add("Temperatura elevada", "temperature")
        if item.key.startswith("battery:") and compare("health", settings.battery_warn, below=True):
            add("Capacidad de batería reducida", "health")
        if item.key.startswith("service:"):
            if values.get("state") == "Fallido":
                add("Servicio fallido", "state", critical=True)
            elif values.get("state") == "Detenido":
                add("Servicio detenido", "state")
        if item.key.startswith("smart:"):
            if values.get("passed") is False:
                add("SMART reporta un fallo", "passed", critical=True)
            sectors = tuple(key for key in ("pending", "offline", "reallocated") if compare(key, 1))
            if sectors:
                add("SMART registra sectores problemáticos", *sectors)
            errors = tuple(key for key in ("ata_errors", "reported", "crc", "media_errors") if compare(key, 1))
            if errors:
                add("SMART registra errores históricos. Revisa la última prueba y el registro.", *errors)
    return findings


def summarize(components: list[Component], findings: list[Finding]) -> tuple[
    Literal["normal", "warning", "critical", "unknown"], bool
]:
    limited = not components or any(item.availability != "normal" for item in components)
    if any(finding.status == "critical" for finding in findings):
        return "critical", limited
    if findings:
        return "warning", limited
    return ("unknown" if limited else "normal"), limited


def snapshot(settings: Settings, group: str, components: list[Component]) -> Snapshot:
    findings = evaluate(components, settings)
    health, limited = summarize(components, findings)
    return Snapshot(
        mode=settings.mode, group=group, captured_at=datetime.now(timezone.utc),
        components=components, findings=findings, health=health, limited=limited,
    )
