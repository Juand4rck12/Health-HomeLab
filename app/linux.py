from collections.abc import Callable
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import time

import psutil

from .core import Component, Settings, component

SYS = Path("/sys")
VIRTUAL_FS = {"overlay", "squashfs", "tmpfs", "devtmpfs", "proc", "sysfs"}


def read(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def number(path: Path) -> float | None:
    try:
        return float(read(path) or "")
    except ValueError:
        return None


def scaled(value: float | None, factor: float) -> float | None:
    return round(value / factor, 2) if value is not None else None


def run(args: list[str], timeout: float = 3) -> tuple[int, str]:
    result = subprocess.run(
        args, shell=False, capture_output=True, text=True, errors="replace", timeout=timeout,
        env={"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"},
    )
    if len(result.stdout) > 1_000_000:
        raise ValueError("Unexpected command output")
    if result.returncode and any(
        message in result.stderr.lower() for message in ("permission denied", "access denied")
    ):
        raise PermissionError
    return result.returncode, result.stdout


def safe(key: str, title: str, source: str, collect: Callable[[], list[Component]]) -> list[Component]:
    try:
        return collect()
    except (PermissionError, psutil.AccessDenied):
        reason = "Permisos insuficientes"
    except FileNotFoundError:
        reason = "Herramienta no instalada"
    except subprocess.TimeoutExpired:
        reason = "Tiempo de consulta agotado"
    except (OSError, ValueError, psutil.Error):
        reason = "No se pudo obtener la lectura"
    return [component(key, title, source, availability="unavailable", reason=reason)]


def overview() -> list[Component]:
    return [
        *safe("system", "Sistema", "Linux", system),
        *safe("memory", "Memoria", "psutil", memory),
        *safe("temperatures", "Temperaturas", "hwmon", thermal),
        *safe("mounts", "Sistemas de archivos", "psutil", mounts),
    ]


def system() -> list[Component]:
    now = time.time()
    boot = psutil.boot_time()
    try:
        os_info = platform.freedesktop_os_release()
    except OSError:
        os_info = {}
    averages = [
        (f"load{minutes}", f"Carga de {minutes} min", round(value, 2), None)
        for minutes, value in zip((1, 5, 15), os.getloadavg())
    ]
    return [component("system", "Sistema", "Linux / psutil",
        ("host", "Servidor", socket.gethostname(), None),
        ("distribution", "Distribución", os_info.get("NAME", platform.system()), None),
        ("version", "Versión", os_info.get("VERSION_ID"), None),
        ("kernel", "Kernel", platform.release(), None),
        ("arch", "Arquitectura", platform.machine(), None),
        ("uptime", "Tiempo activo", int(max(0, now - boot)), "s"),
        ("boot", "Último arranque", datetime.fromtimestamp(boot).astimezone().isoformat(), "datetime"),
        ("time", "Hora del servidor", datetime.fromtimestamp(now).astimezone().isoformat(), "datetime"),
        *averages,
    )]


def memory() -> list[Component]:
    ram, swap = psutil.virtual_memory(), psutil.swap_memory()
    return [
        component("memory", "Memoria RAM", "psutil",
            ("usage", "Uso", ram.percent, "%"),
            ("available_percent", "Disponible", round(100 * ram.available / ram.total, 1), "%"),
            ("available", "Disponible", ram.available, "B"), ("total", "Total usable", ram.total, "B"),
            ("used", "Usada", ram.used, "B"), ("free", "Libre", ram.free, "B"),
            ("cached", "Caché", getattr(ram, "cached", None), "B"),
            ("buffers", "Búferes", getattr(ram, "buffers", None), "B")),
        component("swap", "Intercambio", "psutil",
            ("usage", "Uso", swap.percent, "%"), ("used", "Usado", swap.used, "B"),
            ("total", "Total", swap.total, "B"), ("free", "Disponible", swap.free, "B")),
    ]


def thermal() -> list[Component]:
    items = []
    for device in sorted((SYS / "class/hwmon").glob("hwmon*")):
        name = read(device / "name") or device.name
        identity = str((device / "device").resolve()) if (device / "device").exists() else device.name
        for path in sorted(device.glob("temp*_input")):
            prefix = path.name.removesuffix("_input")
            label = read(device / f"{prefix}_label") or (
                "Tctl" if name == "k10temp" and prefix == "temp1" else prefix
            )
            value = scaled(number(path), 1000)
            high = scaled(number(device / f"{prefix}_max"), 1000)
            critical = scaled(number(device / f"{prefix}_crit"), 1000)
            if value is not None:
                items.append(component(f"thermal:{identity}:{prefix}", f"{name} · {label}", "hwmon",
                    ("temperature", "Lectura térmica", value, "°C"),
                    ("component", "Componente", SENSOR_COMPONENTS.get(name), None),
                    ("high", "Límite alto del equipo", high, "°C"),
                    ("critical", "Límite crítico del equipo", critical, "°C"),
                    ("interpretation", "Tipo de lectura",
                     "Control térmico Tctl" if label.lower() == "tctl" else None, None)))
        for path in sorted(device.glob("fan*_input")):
            speed = number(path)
            if speed is not None:
                items.append(component(f"fan:{identity}:{path.name}", f"{name} · {path.stem}", "hwmon",
                    ("speed", "Velocidad", int(speed), "RPM")))
    if not any(item.key.startswith("thermal:") for item in items):
        items.extend(temperature_fallback())
    return items or [component("temperatures", "Temperaturas", "Linux",
        availability="unavailable", reason="No se detectaron sensores térmicos ni ventiladores")]


SENSOR_COMPONENTS = {
    "k10temp": "CPU", "coretemp": "CPU", "zenpower": "CPU",
    "radeon": "GPU", "amdgpu": "GPU", "nvme": "Almacenamiento", "drivetemp": "Almacenamiento",
}


def temperature_fallback() -> list[Component]:
    readings = getattr(psutil, "sensors_temperatures", dict)()
    items = []
    for name, sensors in readings.items():
        for i, sensor in enumerate(sensors):
            items.append(component(f"thermal:{name}:{i}", f"{name} · {sensor.label or i + 1}", "psutil",
                ("temperature", "Lectura térmica", sensor.current, "°C"),
                ("component", "Componente", SENSOR_COMPONENTS.get(name), None),
                ("high", "Límite alto del equipo", sensor.high, "°C"),
                ("critical", "Límite crítico del equipo", sensor.critical, "°C")))
    if not items:
        items = safe("temperatures", "Temperaturas", "lm-sensors", lm_sensors)
    return items


def lm_sensors() -> list[Component]:
    code, output = run(["/usr/bin/sensors", "-j"])
    if code != 0:
        return []
    items = []
    for chip, sensors in json.loads(output).items():
        for label, fields in sensors.items():
            if not isinstance(fields, dict):
                continue
            for key, value in fields.items():
                if key.startswith("temp") and key.endswith("_input") and type(value) in (int, float):
                    prefix = key.removesuffix("_input")
                    items.append(component(f"thermal:{chip}:{key}", f"{chip} · {label}", "lm-sensors",
                        ("temperature", "Lectura térmica", value, "°C"),
                        ("component", "Componente", SENSOR_COMPONENTS.get(chip.split("-")[0]), None),
                        ("high", "Límite alto del equipo", fields.get(prefix + "_max"), "°C"),
                        ("critical", "Límite crítico del equipo", fields.get(prefix + "_crit"), "°C")))
    return items


def physical_disks() -> list[Path]:
    return [
        path for path in sorted((SYS / "block").iterdir())
        if (path / "device").exists() and not path.name.startswith(("loop", "ram", "zram", "sr"))
    ]


def mounts() -> list[Component]:
    items = []
    seen = set()
    for part in psutil.disk_partitions():
        if not part.device.startswith("/dev/") or part.fstype in VIRTUAL_FS:
            continue
        identity = (os.path.realpath(part.device), part.fstype)
        if identity in seen:
            continue
        seen.add(identity)
        key = f"mount:{part.mountpoint}"
        def collect_mount() -> list[Component]:
            usage = psutil.disk_usage(part.mountpoint)
            return [component(key, part.mountpoint, "psutil",
                ("device", "Dispositivo", part.device, None), ("fs", "Sistema de archivos", part.fstype, None),
                ("usage", "Ocupación", usage.percent, "%"), ("total", "Capacidad", usage.total, "B"),
                ("free", "Disponible", usage.free, "B"), ("used", "Usado", usage.used, "B"))]
        items += safe(key, part.mountpoint, "psutil", collect_mount)
    return items or [component("mounts", "Sistemas de archivos", "psutil",
        availability="unavailable", reason="No se encontraron montajes locales compatibles")]


def disk_inventory() -> list[Component]:
    items = []
    for path in physical_disks():
        rotational = number(path / "queue/rotational")
        sectors = number(path / "size")
        items.append(component(f"disk:{path.name}", path.name, "sysfs",
            ("model", "Modelo", read(path / "device/model"), None),
            ("vendor", "Fabricante", read(path / "device/vendor"), None),
            ("type", "Tipo", {0: "Unidad de estado sólido", 1: "Disco mecánico"}.get(rotational), None),
            ("size", "Capacidad física", int(sectors * 512) if sectors is not None else None, "B")))
    return items or [component("disks", "Discos físicos", "sysfs", availability="unavailable",
        reason="No se encontraron discos físicos compatibles")]


def rate(before: int, after: int, seconds: float) -> float | None:
    return round((after - before) / seconds, 1) if seconds > 0 and after >= before else None


def cpu_usage(before, after) -> float | None:
    delta = {key: max(0, getattr(after, key) - value) for key, value in before._asdict().items()}
    total = sum(value for key, value in delta.items() if key not in ("guest", "guest_nice"))
    idle = delta.get("idle", 0) + delta.get("iowait", 0)
    return round(100 * (total - idle) / total, 1) if total > 0 else None


def cpu_info() -> list[Component]:
    info = {}
    for line in (read(Path("/proc/cpuinfo")) or "").splitlines():
        key, _, value = line.partition(":")
        info.setdefault(key.strip(), value.strip())
    freq = psutil.cpu_freq()
    return [component("processor", "Procesador", "procfs / psutil",
        ("model", "Modelo", info.get("model name") or platform.processor() or None, None),
        ("vendor", "Fabricante", info.get("vendor_id"), None),
        ("physical", "Núcleos físicos", psutil.cpu_count(logical=False), None),
        ("logical", "Núcleos lógicos", psutil.cpu_count(), None),
        ("current", "Frecuencia actual", freq.current if freq else None, "MHz"),
        ("min", "Frecuencia mínima", freq.min or None if freq else None, "MHz"),
        ("max", "Frecuencia máxima", freq.max or None if freq else None, "MHz"))]


def activity() -> list[Component]:
    def counters() -> tuple:
        return (psutil.cpu_times(), psutil.cpu_times(percpu=True),
            psutil.net_io_counters(pernic=True, nowrap=False) or {},
            psutil.disk_io_counters(perdisk=True, nowrap=False) or {})
    start = time.monotonic()
    cpu0, cores0, net0, disk0 = counters()
    time.sleep(0.5)
    cpu1, cores1, net1, disk1 = counters()
    seconds = time.monotonic() - start
    usage = cpu_usage(cpu0, cpu1)
    items = [component("cpu", "Uso de CPU", "psutil",
        ("usage", "Uso total", usage, "%"),
        *((f"core{i}", f"CPU {i}", cpu_usage(a, b), "%") for i, (a, b) in enumerate(zip(cores0, cores1))),
        availability="normal" if usage is not None else "unknown")]
    for path in physical_disks():
        b = disk1.get(path.name)
        a = disk0.get(path.name)
        if b is not None:
            items.append(component(f"io:{path.name}", path.name, "psutil",
                ("read", "Lectura", rate(a.read_bytes, b.read_bytes, seconds) if a else None, "B/s"),
                ("write", "Escritura", rate(a.write_bytes, b.write_bytes, seconds) if a else None, "B/s"),
                ("read_total", "Lectura acumulada", b.read_bytes, "B"),
                ("write_total", "Escritura acumulada", b.write_bytes, "B")))
    addresses, stats = psutil.net_if_addrs(), psutil.net_if_stats()
    for name in sorted(addresses.keys() | net1.keys() | stats.keys()):
        a, b = net0.get(name), net1.get(name)
        link = stats.get(name)
        items.append(component(f"net:{name}", name, "psutil",
            ("link", "Enlace", ("Conectada" if link.isup else "Desconectada") if link else None, None),
            ("speed", "Velocidad negociada", link.speed if link and link.speed > 0 else None, "Mb/s"),
            *((label.lower(), label, ", ".join(
                addr.address for addr in addresses.get(name, []) if addr.family == family
            ) or None, None) for family, label in ((socket.AF_INET, "IPv4"), (socket.AF_INET6, "IPv6"))),
            ("rx", "Descarga", rate(a.bytes_recv, b.bytes_recv, seconds) if a and b else None, "B/s"),
            ("tx", "Subida", rate(a.bytes_sent, b.bytes_sent, seconds) if a and b else None, "B/s"),
            ("rx_total", "Recibido", b.bytes_recv if b else None, "B"),
            ("tx_total", "Enviado", b.bytes_sent if b else None, "B"),
            *((key, label, getattr(b, key, None), None) for key, label in (
                ("errin", "Errores de recepción"), ("errout", "Errores de envío"),
                ("dropin", "Recepción descartada"), ("dropout", "Envío descartado")))))
    return items


def battery_health(full: float | None, design: float | None) -> float | None:
    return round(100 * full / design, 1) if full is not None and full >= 0 and design and design > 0 else None


def power() -> list[Component]:
    supplies = sorted((SYS / "class/power_supply").glob("*"))
    supplies = [p for p in supplies if read(p / "scope") != "Device"]
    ac = [number(p / "online") for p in supplies if read(p / "type") in ("Mains", "USB", "USB_C")]
    ac = [value for value in ac if value is not None]
    summary = psutil.sensors_battery()
    items = [component("power", "Alimentación", "sysfs / psutil",
        ("ac", "Adaptador conectado", bool(any(ac)) if ac else summary.power_plugged if summary else None, None))]
    batteries = [p for p in supplies if read(p / "type") == "Battery" and number(p / "present") != 0]
    if not batteries:
        items.append(component("battery", "Batería", "sysfs", availability="unavailable",
            reason="No se detectó una batería del sistema"))
    for p in batteries:
        full, design = number(p / "energy_full"), number(p / "energy_full_design")
        unit = "Wh"
        if full is None or design is None:
            full, design = number(p / "charge_full"), number(p / "charge_full_design")
            unit = "Ah"
        status = {"Charging": "Cargando", "Discharging": "Descargando", "Full": "Cargada",
                  "Not charging": "Sin cargar"}.get(read(p / "status"))
        seconds = summary.secsleft if summary and len(batteries) == 1 and summary.secsleft >= 0 and status == "Descargando" else None
        items.append(component(f"battery:{p.name}", p.name, "sysfs / psutil",
            ("present", "Presente", True, None), ("charge", "Carga", number(p / "capacity"), "%"),
            ("state", "Estado", status, None), ("remaining", "Autonomía estimada", seconds, "s"),
            ("voltage", "Voltaje", scaled(number(p / "voltage_now"), 1e6), "V"),
            ("current", "Corriente", scaled(number(p / "current_now"), 1e6), "A"),
            ("power", "Potencia de batería", scaled(number(p / "power_now"), 1e6), "W"),
            ("full", "Capacidad de carga completa", scaled(full, 1e6), unit),
            ("design", "Capacidad de diseño", scaled(design, 1e6), unit),
            ("health", "Salud estimada", battery_health(full, design), "%")))
    return items


def services(settings: Settings) -> list[Component]:
    items = []
    deadline = time.monotonic() + 5
    for name in settings.services:
        def collect() -> list[Component]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired("systemctl", 5)
            _, output = run(["/usr/bin/systemctl", "show", "--no-pager",
                "--property=LoadState,ActiveState", "--", name], min(1.5, remaining))
            values = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
            status = ("No instalado" if values.get("LoadState") == "not-found" else
                {"active": "En ejecución", "inactive": "Detenido", "failed": "Fallido",
                 "activating": "Iniciando", "deactivating": "Deteniendo"}.get(values.get("ActiveState")))
            return [component(f"service:{name}", name, "systemd", ("state", "Estado", status, None),
                availability="normal" if status else "unavailable",
                reason=None if status else "No se pudo consultar systemd")]
        items.extend(safe(f"service:{name}", name, "systemd", collect))
    return items


def processes() -> list[Component]:
    def capture() -> dict:
        items = {}
        for proc in psutil.process_iter(("name", "create_time", "cpu_times", "memory_info", "status")):
            try:
                info = proc.info
                if info["create_time"] is not None:
                    items[(proc.pid, info["create_time"])] = info
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return items

    def cpu_time(info: dict) -> float | None:
        timing = info["cpu_times"]
        return timing.user + timing.system if timing else None

    start = time.monotonic()
    before = {key: cpu_time(info) for key, info in capture().items()}
    time.sleep(0.5)
    after = capture()
    elapsed = time.monotonic() - start
    total = psutil.virtual_memory().total
    ranking = []
    for key, info in after.items():
        first, last = before.get(key), cpu_time(info)
        cpu = rate(first * 100, last * 100, elapsed) if first is not None and last is not None else None
        ram = info["memory_info"].rss if info["memory_info"] else None
        ranking.append((key[0], info["name"], cpu, ram))
    items = [component("process-count", "Resumen de procesos", "psutil",
        ("count", "Procesos detectados", len(after), None),
        ("running", "En ejecución", sum(x["status"] == psutil.STATUS_RUNNING for x in after.values()), None))]
    for index, label in ((2, "CPU"), (3, "RAM")):
        ranked = sorted((row for row in ranking if row[index] is not None), key=lambda row: -row[index])
        for pid, name, cpu, ram in ranked[:5]:
            items.append(component(f"proc:{label}:{pid}", f"{label} · {name or pid}", "psutil",
                ("pid", "PID", pid, None), ("cpu", "CPU", cpu, "%"),
                ("ram", "Memoria", ram, "B"),
                ("ram_pct", "Memoria", round(100 * ram / total, 2) if ram is not None else None, "%")))
    return items
