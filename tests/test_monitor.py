from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import runpy
import subprocess
from threading import Event

from fastapi.testclient import TestClient
import pytest

from app import linux
from app.core import GROUPS, Settings, Snapshot, component, evaluate
from app.demo import demo
from app.integrations import optional_integration, smart_row
from app.main import create_app


@pytest.mark.parametrize("scenario", ["normal", "warning", "critical", "unavailable"])
def test_demo_all_groups_share_schema(scenario):
    with TestClient(create_app(Settings("demo", scenario))) as client:
        for group in GROUPS:
            payload = Snapshot.model_validate(client.get(f"/api/{group}").json())
            assert payload.mode == "demo"
            assert payload.captured_at.tzinfo is not None
            assert payload.components
            assert all(item.source == "Demostración" for item in payload.components)
            assert payload.components == demo(group, Settings("demo", scenario))


def test_no_collection_on_startup_static_or_availability():
    calls = []
    def provider(group, settings):
        calls.append(group)
        return []
    with TestClient(create_app(Settings("demo"), provider)) as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/dashboard.js").status_code == 200
        assert client.get("/api/availability").status_code == 200
        assert calls == []
        assert client.post("/api/smart").status_code == 405
        assert client.get("/api/unknown").status_code == 422
        assert client.get("/api/smart").headers["cache-control"] == "no-store"
        assert calls == ["smart"]


def test_slow_and_failed_group_isolated_from_overview():
    entered, release = Event(), Event()
    def provider(group, settings):
        if group == "smart":
            entered.set()
            release.wait(5)
            raise OSError("Private diagnostic data")
        return demo(group, settings)
    with TestClient(create_app(Settings("demo"), provider)) as client, ThreadPoolExecutor() as pool:
        smart = pool.submit(client.get, "/api/smart")
        try:
            assert entered.wait(2)
            assert client.get("/api/overview").json()["components"][0]["key"] == "system"
            assert not smart.done()
        finally:
            release.set()
        response = smart.result()
        assert response.json()["components"][0]["availability"] == "unavailable"
        assert "Private diagnostic data" not in response.text


def test_duplicate_concurrent_requests_share_sample(monkeypatch):
    from concurrent.futures import Future
    from app import main

    class ObservedFuture(Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout)

    entered, waiting, release = Event(), Event(), Event()
    monkeypatch.setattr(main, "Future", ObservedFuture)
    count = []
    def provider(group, settings):
        count.append(group)
        entered.set()
        release.wait(5)
        return demo(group, settings)
    with TestClient(create_app(Settings("demo"), provider)) as client, ThreadPoolExecutor() as pool:
        first = pool.submit(client.get, "/api/smart")
        try:
            assert entered.wait(2)
            second = pool.submit(client.get, "/api/smart")
            assert waiting.wait(2)
        finally:
            release.set()
        assert first.result().json() == second.result().json()
        assert count == ["smart"]
        client.get("/api/smart")
        assert count == ["smart", "smart"]


def test_cpu_rates_and_counter_reset():
    times = namedtuple("Times", "user system idle iowait guest guest_nice")
    first = times(10, 5, 30, 3, 2, 1)
    second = times(12, 6, 34, 5, 3, 2)
    assert linux.cpu_usage(first, second) == 33.3
    assert linux.cpu_usage(first, first) is None
    assert linux.rate(500, 600, .5) == 200
    assert linux.rate(500, 10, 1) is None
    assert linux.rate(500, 600, 0) is None


def test_memory_pressure_uses_available_ram(monkeypatch):
    ram = namedtuple("RAM", "total used available free percent cached buffers")
    swap = namedtuple("Swap", "total used free percent")
    monkeypatch.setattr(linux.psutil, "virtual_memory", lambda: ram(100, 60, 40, 1, 60, 38, 1))
    monkeypatch.setattr(linux.psutil, "swap_memory", lambda: swap(0, 0, 0, 0))
    assert not evaluate(linux.memory(), Settings("real"))
    assert linux.battery_health(30, 40) == 75
    assert linux.battery_health(30, 0) is None


def test_smart_json_historical_errors_and_self_test():
    project = runpy.run_path(str(Path("tools/health-homelab-smart")))["project"]
    readings = project({
        "smart_status": {"passed": True},
        "power_on_time": {"hours": 8542},
        "ata_smart_error_log": {"summary": {"count": 6299, "table": [{"error_description": "UNC"}]}},
        "ata_smart_self_test_log": {"standard": {"table": [{"status": {"value": 0}, "lifetime_hours": 8300}]}},
        "ata_smart_attributes": {"table": [
            {"name": name, "raw": {"value": value}} for name, value in [
                ("Reported_Uncorrect", 3379), ("Reallocated_Sector_Ct", 0),
                ("Current_Pending_Sector", 0), ("Offline_Uncorrectable", 0),
                ("Total_LBAs_Written", 12345),
            ]
        ]},
    })
    assert readings["hours"] == 8542
    assert readings["latest_type"] == "UNC"
    assert "Total_LBAs_Written" not in readings
    row = smart_row({"name": "sda", "status": "ok", "values": readings})
    assert any(field.value == "Completada sin errores · 8300 h" for field in row.metrics)
    assert [finding.status for finding in evaluate([row], Settings("real"))] == ["warning"]
    readings["passed"] = False
    row = smart_row({"name": "sda", "status": "ok", "values": readings})
    assert any(finding.status == "critical" for finding in evaluate([row], Settings("real")))


def test_missing_sensors_are_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(linux, "SYS", tmp_path)
    monkeypatch.setattr(linux.psutil, "sensors_temperatures", dict, raising=False)
    monkeypatch.setattr(linux, "run", lambda _: (1, ""))
    assert linux.thermal()[0].availability == "unavailable"


def test_legacy_k10temp_marks_control_reading(tmp_path, monkeypatch):
    sensor = tmp_path / "class/hwmon/hwmon0"
    sensor.mkdir(parents=True)
    (sensor / "name").write_text("k10temp")
    (sensor / "temp1_input").write_text("58500")
    monkeypatch.setattr(linux, "SYS", tmp_path)
    item, = linux.thermal()
    assert "Tctl" in item.title
    assert any(field.value == "Control térmico Tctl" for field in item.metrics)


@pytest.mark.parametrize("name", ["smart", "docker"])
def test_restricted_integration_states(name, monkeypatch):
    assert optional_integration(name, False)[0].reason == "Acceso restringido sin habilitar"
    monkeypatch.setattr("app.integrations.run", lambda *args: (1, ""))
    assert "Permisos insuficientes" in optional_integration(name, True)[0].reason
    monkeypatch.setattr("app.integrations.run", lambda *args: (0, '{"status":"missing","rows":[]}'))
    assert optional_integration(name, True)[0].reason == "Herramienta no instalada"


def test_command_timeout_and_partial_metrics(monkeypatch):
    def timeout(*args):
        raise subprocess.TimeoutExpired("sensors", 3)
    monkeypatch.setattr("app.integrations.run", timeout)
    assert optional_integration("smart", True)[0].reason == "Tiempo de consulta agotado"
    monkeypatch.setattr(linux, "system", lambda: [component("system", "Sistema", "Linux")])
    monkeypatch.setattr(linux, "mounts", lambda: [])
    monkeypatch.setattr(linux, "thermal", timeout)
    result = linux.overview()
    assert any(row.key == "memory" and row.availability == "normal" for row in result)
    assert any(row.key == "temperatures" and row.availability == "unavailable" for row in result)


def test_settings_require_explicit_valid_mode(monkeypatch):
    monkeypatch.delenv("MONITOR_MODE", raising=False)
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("MONITOR_MODE", "demo")
    monkeypatch.setenv("MONITOR_SERVICES", "--fail.service")
    with pytest.raises(ValueError):
        Settings.from_env()
