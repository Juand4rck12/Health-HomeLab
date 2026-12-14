from .core import Component, Settings, component
from .integrations import docker_row, smart_row


def demo(group: str, settings: Settings) -> list[Component]:
    scenario = settings.scenario
    warning = scenario == "warning"
    critical = scenario == "critical"
    if scenario == "unavailable" and group in ("smart", "docker"):
        return [component(group, {"smart": "SMART", "docker": "Docker"}[group], "Demostración",
            availability="unavailable", reason="Permisos insuficientes")]
    if group == "overview":
        return [
            component("system", "Sistema", "Demostración",
                ("host", "Servidor", "juan-svr", None),
                ("distribution", "Distribución", "Ubuntu Server", None),
                ("version", "Versión", "24.04 LTS", None), ("kernel", "Kernel", "6.8.0-155-generic", None),
                ("arch", "Arquitectura", "x86_64", None), ("uptime", "Tiempo activo", 424782, "s"),
                ("boot", "Último arranque", "2026-12-09T09:30:00-05:00", "datetime"),
                ("time", "Hora del servidor", "2026-12-14T07:29:42-05:00", "datetime"),
                ("load1", "Carga de 1 min", 0.74, None), ("load5", "Carga de 5 min", 0.51, None),
                ("load15", "Carga de 15 min", 0.45, None)),
            component("memory", "Memoria RAM", "Demostración", ("usage", "Uso", 96 if critical else 62, "%"),
                ("total", "Total usable", 3543348019, "B"),
                ("available_percent", "Disponible", 4 if critical else 38, "%"),
                ("available", "Disponible", 141733920 if critical else 1346472249, "B"),
                ("used", "Usada", 3401614099 if critical else 2196875770, "B"),
                ("cached", "Caché", 424782000, "B"), ("buffers", "Búferes", 28772352, "B")),
            component("swap", "Intercambio", "Demostración", ("usage", "Uso", 8, "%"),
                ("used", "Usado", 627065225, "B"), ("total", "Total", 7838315315, "B"),
                ("free", "Disponible", 7211250090, "B")),
            component("thermal:cpu", "k10temp · Tctl", "Demostración",
                ("temperature", "Lectura térmica", None if scenario == "unavailable" else 99 if critical else 58.5, "°C"),
                ("component", "Componente", "CPU", None), ("high", "Límite alto del equipo", 85, "°C"),
                ("critical", "Límite crítico del equipo", 95, "°C"),
                ("interpretation", "Tipo de lectura", "Control térmico Tctl", None),
                availability="unavailable" if scenario == "unavailable" else "normal",
                reason="Sensor sin lectura" if scenario == "unavailable" else None),
            component("thermal:gpu", "radeon · temp1", "Demostración",
                ("temperature", "Lectura térmica", 54, "°C"), ("component", "Componente", "GPU", None)),
            component("mount:/", "/", "Demostración", ("device", "Dispositivo", "/dev/sda2", None),
                ("fs", "Sistema de archivos", "ext4", None), ("usage", "Ocupación", 42, "%"),
                ("total", "Capacidad", 498000000000, "B"), ("used", "Usado", 209160000000, "B"),
                ("free", "Disponible", 288840000000, "B")),
        ]
    if group == "activity":
        return [
            component("cpu", "Uso de CPU", "Demostración", ("usage", "Uso total", 93 if critical else 24.5, "%"),
                ("core0", "CPU 0", 90 if critical else 19, "%"), ("core1", "CPU 1", 96 if critical else 30, "%")),
            component("io:sda", "sda", "Demostración", ("read", "Lectura", 16420, "B/s"),
                ("write", "Escritura", 49200, "B/s"), ("read_total", "Lectura acumulada", 5332804000, "B"),
                ("write_total", "Escritura acumulada", 2649360000, "B")),
            component("net:enp2s0", "enp2s0", "Demostración", ("link", "Enlace", "Conectada", None),
                ("speed", "Velocidad negociada", 100, "Mb/s"), ("ipv4", "IPv4", "192.168.1.20", None),
                ("rx", "Descarga", 12000, "B/s"), ("tx", "Subida", 2300, "B/s"),
                ("rx_total", "Recibido", 5002944800, "B"), ("tx_total", "Enviado", 530043300, "B"),
                ("dropin", "Recepción descartada", 0, None), ("errin", "Errores de recepción", 0, None)),
        ]
    if group == "hardware":
        return [
            component("processor", "Procesador", "Demostración", ("model", "Modelo", "AMD E1-6015 APU", None),
                ("vendor", "Fabricante", "AMD", None), ("physical", "Núcleos físicos", 2, None),
                ("logical", "Núcleos lógicos", 2, None), ("current", "Frecuencia actual", 998, "MHz"),
                ("max", "Frecuencia máxima", 1400, "MHz")),
            component("disk:sda", "sda", "Demostración", ("model", "Modelo", "ST500LT012-1DG142", None),
                ("vendor", "Fabricante", "Seagate", None), ("type", "Tipo", "Disco mecánico", None),
                ("size", "Capacidad física", 500107862016, "B")),
            component("power", "Alimentación", "Demostración", ("ac", "Adaptador conectado", True, None)),
            component("battery:BAT0", "BAT0", "Demostración", ("charge", "Carga", 100, "%"),
                ("state", "Estado", "Cargada", None), ("health", "Salud estimada", 72, "%"),
                ("full", "Capacidad de carga completa", 28.8, "Wh"), ("design", "Capacidad de diseño", 40, "Wh")),
        ]
    if group == "services":
        return [
            component(f"service:{name}", name, "Demostración", ("state", "Estado",
                "Fallido" if critical and name.startswith("docker.") else "En ejecución", None))
            for name in settings.services
        ]
    if group == "processes":
        return [
            component("process-count", "Resumen de procesos", "Demostración",
                ("count", "Procesos detectados", 116, None), ("running", "En ejecución", 2, None)),
            *(component(f"proc:{pid}", name, "Demostración", ("pid", "PID", pid, None),
                ("cpu", "CPU", cpu, "%"), ("ram", "Memoria", ram, "B"))
                for name, pid, cpu, ram in (("node", 1024, 4.3, 154000000), ("python", 4071, 3.2, 92000000),
                                            ("dockerd", 465, 1.5, 48200000))),
        ]
    if group == "smart":
        item = smart_row({"name": "sda", "status": "ok", "values": {
            "passed": not critical, "hours": 8542, "cycles": 1271, "temperature": 34,
            "reallocated": 0, "pending": 0, "offline": 0, "reported": 3379 if warning else 0,
            "ata_errors": 6299 if warning else 0, "crc": 0, "load_cycles": 32415,
            "latest_type": "UNC" if warning else None, "latest_hours": 8219 if warning else None,
            "tests": [{"code": 0, "hours": 8230}],
        }})
        item.source = "Demostración"
        return [item]
    items = [docker_row({
        "name": name, "image": image, "state": state, "status": "Up 4 days" if state == "running" else "",
        "ports": ports, "cpu": "1.20%" if state == "running" else None,
        "memory": "112 MiB / 1 GiB" if state == "running" else None,
        "memory_percent": "10.94%" if state == "running" else None,
    }) for name, image, state, ports in (
        ("n8n", "n8nio/n8n", "running", "127.0.0.1:5678 → 5678/tcp"),
        ("open-webui", "ghcr.io/open-webui/open-webui", "exited", ""),
    )]
    for item in items:
        item.source = "Demostración"
    return [component("docker", "Motor Docker", "Demostración",
        ("running", "Contenedores en ejecución", 1, None), ("other", "Contenedores no activos", 1, None)), *items]
