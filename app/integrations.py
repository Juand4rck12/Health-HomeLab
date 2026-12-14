import json

from .core import Component, component
from .linux import run, safe

MESSAGES = {
    "missing": "Herramienta no instalada",
    "engine": "Motor local de Docker inaccesible",
    "unsupported": "No se pudo comprobar el reposo o el tipo de dispositivo de forma segura",
    "sleeping": "Disco en reposo. Se omitió SMART",
    "timeout": "Tiempo de consulta agotado",
    "failed": "No se pudo obtener la lectura",
}
SMART_FIELDS = (
    ("hours", "Horas de uso", "h"), ("cycles", "Ciclos de encendido", None),
    ("temperature", "Temperatura", "°C"), ("reallocated", "Sectores reasignados", None),
    ("pending", "Sectores pendientes", None), ("offline", "Sectores incorregibles sin conexión", None),
    ("reported", "Errores incorregibles reportados", None), ("ata_errors", "Errores ATA históricos", None),
    ("crc", "Errores CRC de interfaz", None), ("load_cycles", "Ciclos de carga", None),
    ("media_errors", "Errores de integridad del medio", None),
    ("latest", "Registro del último error ATA", None),
    ("latest_type", "Descripción del último error", None),
    ("latest_hours", "Horas de funcionamiento en el último error", "h"),
)
DOCKER_STATES = {
    "running": "En ejecución", "exited": "Detenido", "dead": "Fallido",
    "created": "Creado", "paused": "Pausado", "restarting": "Reiniciando", "removing": "Eliminando",
}


def smart_row(row: dict) -> Component:
    name, state = row["name"], row["status"]
    values = row.get("values", {})
    passed = values.get("passed")
    tests = []
    for index, test in enumerate(values.get("tests", []), 1):
        code = test.get("code")
        outcome = {0: "Completada sin errores", 1: "Cancelada", 2: "Interrumpida",
                   7: "Error de lectura", 15: "En curso"}.get(code >> 4) if type(code) is int else None
        if outcome is None and type(code) is int:
            outcome = f"Código de resultado {code}"
        hours = test.get("hours")
        description = " · ".join(str(part) for part in (outcome, f"{hours} h" if hours is not None else None) if part)
        tests.append((f"test{index}", f"Autoprueba {index}", description or None, None))
    identity = row.get("identity")
    return component(f"smart:{name}:{identity}" if identity else f"smart:{name}", f"SMART · {name}", "smartctl",
        ("passed", "Evaluación SMART aprobada", passed, None),
        *((key, label, values.get(key), unit) for key, label, unit in SMART_FIELDS), *tests,
        availability=("normal" if passed is not None else "unknown") if state == "ok" else "unavailable",
        reason=("Evaluación SMART no informada" if passed is None else None)
        if state == "ok" else MESSAGES.get(state, MESSAGES["failed"]))


def docker_row(row: dict) -> Component:
    name = row["name"]
    memory = (row.get("memory") or "").partition(" / ")
    return component(f"container:{name}", name, "Docker",
        ("image", "Imagen", row.get("image"), None),
        ("state", "Estado", DOCKER_STATES.get(row["state"]), None),
        ("uptime", "Tiempo en ejecución", docker_uptime(row.get("status")) if row["state"] == "running" else None, "s"),
        ("ports", "Puertos", row.get("ports") or None, None),
        ("cpu", "CPU", percent(row.get("cpu")), "%"),
        ("memory", "Memoria utilizada", memory[0] or None, None),
        ("limit", "Límite de memoria", memory[2] or None, None),
        ("memory_percent", "Uso de memoria", percent(row.get("memory_percent")), "%"))


def percent(value: str | None) -> float | None:
    try:
        return float(value.removesuffix("%")) if value else None
    except ValueError:
        return None


def docker_uptime(value: str | None) -> int | None:
    parts = (value or "").split()
    units = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
    if len(parts) >= 3 and parts[0] == "Up":
        if parts[1:3] == ["Less", "than"]:
            return None
        unit = units.get(parts[2].rstrip("s"))
        if parts[1].isdigit() and unit:
            return int(parts[1]) * unit
    return None


def optional_integration(name: str, enabled: bool) -> list[Component]:
    title = "SMART" if name == "smart" else "Docker"

    def unavailable(reason: str) -> list[Component]:
        return [component(name, title, title, availability="unavailable", reason=reason)]

    def collect() -> list[Component]:
        if not enabled:
            return unavailable("Acceso restringido sin habilitar")
        code, output = run(["/usr/bin/sudo", "-n", "--", f"/usr/local/libexec/health-homelab-{name}"], 10)
        if code != 0:
            return unavailable("Permisos insuficientes o utilidad sin instalar")
        payload = json.loads(output)
        if payload["status"] != "ok":
            return unavailable(MESSAGES.get(payload["status"], MESSAGES["failed"]))
        render = smart_row if name == "smart" else docker_row
        items = [render(row) for row in payload["rows"]]
        if name == "docker":
            running = sum(row["state"] == "running" for row in payload["rows"])
            items.insert(0, component("docker", "Motor Docker", "Docker",
                ("running", "Contenedores en ejecución", running, None),
                ("other", "Contenedores no activos", len(payload["rows"]) - running, None)))
        return items or unavailable("No se encontraron dispositivos compatibles")

    return safe(name, title, title, collect)
