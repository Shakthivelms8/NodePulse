# NodePulse technical notes

## Architecture

One FastAPI application serves the API and static dashboard through one Uvicorn worker. A background thread reads metrics every five seconds and the HTTP handlers serve the latest snapshot from memory. One Python slim container runs as UID 10001 with a half-core CPU quota, a 128 MiB memory limit, and up to three 5 MB log files. The runtime needs no external services, host directory mounts, or Docker socket.

## Metrics and recovery semantics

CPU uses the delta in cgroup CPU time divided by monotonic elapsed time. The first sample establishes a baseline. Memory uses `memory.current`, including accounted file cache. Percentages use the visible cgroup quota or memory limit. With no finite limit, the dashboard can show cores or bytes. On cgroup v1 or if counters are unreadable, the affected values are unavailable. Docker CLI CPU and memory percentages use different denominators or accounting conventions and can differ from these readings.

Disk usage describes the filesystem backing the container root. It can include data shared with other containers and the Docker host. WSL virtual capacity can exceed free physical space on Windows.

Docker checks `/health` every five seconds with a two-second timeout, a five-second startup grace period, and three retries. `unless-stopped` allows Docker to restart the service after its primary process exits. An unhealthy process that is still running requires investigation and operator action. Uvicorn handles the normal stop signal and shuts down gracefully. A single container can be unavailable during startup, restart, or host downtime, and frequent exits can incur restart backoff.

The crash simulation is intended for loopback-only testing. The endpoint checks the request origin and a per-process CSRF token and accepts one scheduled exit per process. Keep it disabled during routine operation.

## Run tests

Use Python 3.13 in a project virtual environment. On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

On Linux, use `.venv/bin/python` in place of the Windows virtual environment interpreter. The tests cover HTTP routes, the simulation flag and request guards, duplicate crash requests, metric units, unlimited limits, and missing cgroup data. The [recovery procedure](../README.md#5-test-automatic-crash-recovery) exercises a real process exit.

## Local validation

Validated with Ubuntu 24.04 under WSL2, Docker Engine 29.10.1, and Compose 5.8.1. The Compose config passed validation, the image built successfully, and the Windows browser reached the dashboard and observed its sample timestamp advance without navigation. The default POST returned 404 and the instance ID stayed the same. Pytest passed all three cases and emitted one Starlette warning about the test HTTP client dependency.

| Measurement | Observed |
|---|---|
| Image size | 200,826,704 bytes reported by Docker inspect |
| Docker storage | Docker system df reported 200.8 MB of images, 4.096 kB writable container layer, and 225.7 MB of build cache. These categories can share layers. |
| Docker CPU and memory snapshot | 0.29% CPU and 33.27 MiB / 128 MiB memory |
| Cached application snapshot | 0.031 average cores (6.12% of quota) and 43.92 MiB cgroup memory including accounted cache |
| Prebuilt Compose startup | 2.75 s to HTTP on the new instance, 6.84 s for Compose to confirm healthy, including replacement of the previous container |
| Browser recovery | 2.61 s from request to confirmed new instance. First failed probe to confirmation was 2.08 s. Timeline survived reload. |
| Independent WSL recovery probe | 2.03 s between first failed probe and first successful response from the new instance, with approximately 100 ms between requests |
| Docker recovery | Exit code 1, same container ID, restart count increased from 0 to 1, and Docker reported healthy 5.60 s after the exit event |

An independent WSL stability retest on December 3, 2026 returned HTTP 200 on all 25 Windows health probes over 120 seconds, with unchanged application instance ID, healthy container, and restart count 0. After the temporary WSL session ended, Ubuntu stopped and both Windows loopback URLs refused connections. Opening Ubuntu restored the same container automatically. In a separate crash test with Ubuntu held open, the browser confirmed the new instance in 2.62 s, Docker recorded exit code 1 and restart count 0 to 1 on the same container, and Docker marked it healthy 5.83 s after exit.

## Operational runbook

| Symptom | Action |
|---|---|
| Application unavailable | Request `/health` on loopback. Check the port and `docker compose ps -a`. If needed, run the documented Compose startup command and read the logs. |
| Container unhealthy | Inspect `{{json .State.Health.Log}}` with `docker inspect --format` and review `docker compose logs --tail=100 nodepulse`. Restart the service after capturing evidence and addressing the cause. |
| Repeated crashes | Check the restart count, `{{.State.OOMKilled}}`, Docker events, and logs. Stop the service if the loop continues while you diagnose. |
| High resource use | Compare several `docker compose stats` samples and look for CPU saturation or memory pressure. Check `docker system df` and Windows free space if using WSL. |

A future improvement is an independent local HTTP probe that alerts after three consecutive failures. It would detect a sustained outage or an unresponsive application even when its process is still running, and it could operate with the browser closed.
