import pytest
from fastapi.testclient import TestClient

from app import main, metrics


@pytest.mark.parametrize("enabled", [False, True])
def test_http_endpoints_and_crash_gate(monkeypatch, enabled):
    monkeypatch.setenv("ENABLE_CRASH_SIMULATION", str(enabled))
    calls = []
    monkeypatch.setattr(main, "terminate_for_simulation", lambda: calls.append("exit"))
    origin = "http://localhost:8080"

    with TestClient(main.app, base_url=origin) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert "Resource monitor" in client.get("/").text
        assert "Resilience control panel" in client.get("/admin").text
        info = client.get("/api/info").json()
        assert info["instance_id"] and info["uptime_seconds"] >= 0
        config = client.get("/api/admin/config").json()
        assert config["enabled"] is enabled
        assert config["instance_id"] == info["instance_id"]
        assert client.get("/api/admin/crash").status_code == 405
        if not enabled:
            assert config["csrf_token"] is None
            assert client.post("/api/admin/crash", headers={"Origin": origin}).status_code == 404
            assert not calls
            return

        headers = {"Origin": origin, "X-CSRF-Token": config["csrf_token"]}
        assert client.post("/api/admin/crash", headers={**headers, "Origin": "https://example.org"}).status_code == 403
        assert client.post("/api/admin/crash", headers={"Origin": origin}).status_code == 403
        assert client.post("/api/admin/crash", headers={**headers, "Host": "example.org"}).status_code == 403
        assert client.post("/api/admin/crash", headers=headers).status_code == 202
        assert client.post("/api/admin/crash", headers=headers).status_code == 409


def test_metrics_endpoint_and_cgroup_units(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "cgroup_directory", lambda: tmp_path)
    for name, value in {
        "cpu.stat": "usage_usec 1000000",
        "cpu.max": "50000 100000",
        "memory.current": "32",
        "memory.max": "128",
    }.items():
        (tmp_path / name).write_text(value)
    with TestClient(main.app) as client:
        response = client.get("/api/metrics")
        assert response.status_code == 200
        snapshot = response.json()
        assert snapshot["sampled_at"]
        assert snapshot["cpu"] == {"cores_used": None, "quota_cores": 0.5, "percent_of_quota": None}
        assert snapshot["memory"] == {"used_bytes": 32, "limit_bytes": 128, "percent_of_limit": 25}
        assert 0 <= snapshot["disk"]["percent"] <= 100

    sampler = metrics.Sampler(tmp_path)
    sampler.previous_cpu = (1_000_000, 10)
    (tmp_path / "cpu.stat").write_text("usage_usec 1500000")
    with monkeypatch.context() as patch:
        patch.setattr(metrics.time, "monotonic", lambda: 12)
        assert sampler.cpu() == {"cores_used": 0.25, "quota_cores": 0.5, "percent_of_quota": 50}
        (tmp_path / "cpu.max").write_text("max 100000")
        (tmp_path / "cpu.stat").write_text("usage_usec 1750000")
        patch.setattr(metrics.time, "monotonic", lambda: 13)
        assert sampler.cpu() == {"cores_used": 0.25, "quota_cores": None, "percent_of_quota": None}

    (tmp_path / "memory.max").write_text("max")
    assert sampler.memory() == {"used_bytes": 32, "limit_bytes": None, "percent_of_limit": None}
    monkeypatch.setattr(main, "cgroup_directory", lambda: None)
    with TestClient(main.app) as client:
        snapshot = client.get("/api/metrics").json()
        assert all(value is None for value in snapshot["cpu"].values())
        assert all(value is None for value in snapshot["memory"].values())
        assert client.get("/health").status_code == 200
