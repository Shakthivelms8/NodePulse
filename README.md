# NodePulse

NodePulse is a lightweight, local resource monitor and Docker crash recovery demo. Its dashboard shows container CPU and memory, root backing filesystem usage, uptime, HTTP availability, hostname, version, and the latest sample. It refreshes every five seconds and flags stale readings when requests fail.

One FastAPI application serves the API and static dashboard through one Uvicorn worker. A background thread reads metrics every five seconds and the HTTP handlers serve the latest snapshot from memory. One Python slim container runs as UID 10001 with a half-core CPU quota, a 128 MiB memory limit, and up to three 5 MB log files. The runtime needs no external services, host directory mounts, or Docker socket.

The stack uses Python 3.13, FastAPI, Uvicorn, vanilla HTML/CSS/JavaScript, Docker Compose, and Pytest. [GitHub Actions](https://github.com/Shakthivelms8/NodePulse/actions/workflows/ci.yml) runs unit tests, a Docker health smoke test, and a controlled crash recovery check before trusted pushes publish images.

## Quick start

Prerequisites are Docker Engine and Docker Compose. Use a Linux container on a cgroup v2 host for CPU and memory readings. The first build needs access to Docker Hub and PyPI.

From the repository directory:

```sh
docker compose up -d --build
```

For a fresh checkout of the release, run `git clone --branch v1.0.0 https://github.com/Shakthivelms8/NodePulse.git`, then run the Compose command in the cloned directory.

On Windows with Docker Engine in Ubuntu WSL, open an Ubuntu shell in one terminal and leave it open while you use NodePulse:

```powershell
wsl -d Ubuntu-24.04
```

From a second PowerShell terminal in the repository directory:

```powershell
wsl -d Ubuntu-24.04 -- docker compose up -d --build
curl.exe --fail http://localhost:8080/health
```

WSL can stop the Ubuntu distribution after the last active session closes. Docker and NodePulse then become unavailable until Ubuntu starts again. Check `wsl --list --verbose` from PowerShell to see the distribution state without starting it. Use `http://127.0.0.1:8080` to test IPv4 loopback explicitly. [Microsoft's WSL systemd documentation](https://devblogs.microsoft.com/commandline/systemd-support-is-now-available-in-wsl/)

Open [the resource dashboard](http://localhost:8080). Compose publishes port 8080 on IPv4 loopback. Run the remaining Docker examples inside Ubuntu when using WSL, or prefix Docker commands with `wsl -d Ubuntu-24.04 --` from PowerShell.

```sh
curl --fail http://127.0.0.1:8080/health
docker compose ps
docker compose logs --tail=100 nodepulse
docker compose down
```

The health response is HTTP 200 with `{"status":"ok"}`. Leave the container running while using the subsequent examples.

## Run the prebuilt image

The versioned image runs without a source checkout. If port 8080 is already in use by the Compose deployment, stop that deployment before running this example. Keep an Ubuntu session open if Docker runs in WSL.

```sh
docker pull ghcr.io/shakthivelms8/nodepulse:v1.0.0
docker run -d --name nodepulse-image --restart unless-stopped \
  --publish 127.0.0.1:8080:8080 --cpus 0.5 --memory 128m \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --log-opt max-size=5m --log-opt max-file=3 \
  ghcr.io/shakthivelms8/nodepulse:v1.0.0
curl --fail http://127.0.0.1:8080/health
docker inspect --format '{{.State.Health.Status}}' nodepulse-image
```

The image starts with crash simulation disabled. For a controlled local demo, recreate this named container with `--env ENABLE_CRASH_SIMULATION=true` and follow the panel procedure below. Use `docker inspect nodepulse-image` to check its restart count. Restore the default by recreating it without that environment flag.

## HTTP endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Resource dashboard |
| GET | `/health` | HTTP liveness probe |
| GET | `/api/metrics` | Cached CPU, memory, filesystem measurements, and UTC sample time |
| GET | `/api/info` | Version, container hostname, uptime, and startup instance ID |
| GET | `/admin` | Resilience Control Panel |
| GET | `/api/admin/config` | Local simulation state and per-instance CSRF token when enabled |
| POST | `/api/admin/crash` | Schedule a local process crash when explicitly enabled |

## Metrics and recovery semantics

CPU uses the delta in cgroup CPU time divided by monotonic elapsed time. The first sample establishes a baseline. Memory uses `memory.current`, including accounted file cache. Percentages use the visible cgroup quota or memory limit. With no finite limit, the dashboard can show cores or bytes. On cgroup v1 or if counters are unreadable, the affected values are unavailable. Docker CLI CPU and memory percentages use different denominators or accounting conventions and can differ from these readings.

Disk usage describes the filesystem backing the container root. It can include data shared with other containers and the Docker host. WSL virtual capacity can exceed free physical space on Windows.

Docker checks `/health` every five seconds with a two-second timeout, a five-second startup grace period, and three retries. `unless-stopped` allows Docker to restart the service after its primary process exits. An unhealthy process that is still running requires investigation and operator action. Uvicorn handles the normal stop signal and shuts down gracefully. A single container can be unavailable during startup, restart, or host downtime, and frequent exits can incur restart backoff.

## Resilience Control Panel

Use this feature exclusively for controlled local testing. Leave it disabled for routine operation. With the default setting, the button is disabled and the crash POST returns 404. When enabled, the endpoint requires an approved loopback Host and matching Origin, a per-process CSRF token in a custom header, and a POST. The backend accepts only one scheduled exit per process. Keep the service on loopback and avoid proxies or tunnels that publish it. Local programs can call the enabled endpoint and should be trusted during a demonstration.

If Docker runs in WSL, keep the Ubuntu shell open throughout the demo so the browser measures application recovery while Docker remains running.

1. In a Linux or WSL shell, run `ENABLE_CRASH_SIMULATION=true docker compose up -d --wait`. From PowerShell, run `wsl -d Ubuntu-24.04 -- env ENABLE_CRASH_SIMULATION=true docker compose up -d --wait`.
2. Open the [Resilience Control Panel](http://localhost:8080/admin) and wait for at least 10 seconds of application uptime. Record Docker's container ID, restart count, and health before the test.

   ```sh
   docker inspect --format '{{.Id}} restarts={{.RestartCount}} health={{.State.Health.Status}}' "$(docker compose ps -q nodepulse)"
   ```

3. Click **Simulate Application Crash**, then **Confirm crash**. The application acknowledges the request and exits with code 1. Leave the panel open while Docker restarts it.
4. Check that the new application instance ID appears and reload the panel to verify the recorded timeline persists. Repeat the inspection command. The container ID should match, its restart count should increase, and its health should return to `healthy`. Check `/health` and the dashboard again.
5. Restore the default with `ENABLE_CRASH_SIMULATION=false docker compose up -d --wait` or use `wsl -d Ubuntu-24.04 -- env ENABLE_CRASH_SIMULATION=false docker compose up -d --wait` from PowerShell. Changing the flag recreates the container, so record Docker evidence first.

The panel polls approximately every 500 ms during a simulation, using bounded requests without overlap and a 30-second recovery deadline. Success means HTTP responded and the instance ID changed. Request-to-recovery duration includes the delay before exit and the time until the browser confirms a new instance. If the browser saw a failed health probe, it reports the sampled interval from that probe to recovery. A quick outage can fall between probes. Background tabs, reloads, and system clock changes can affect observations. HTTP availability and Docker health are checked separately.

The statistics cover the latest 50 requests for that browser origin. The success rate uses completed attempts. History and pending state live in localStorage, so other browser profiles, origins, cleared storage, and crashes outside the panel affect what the panel can report. Use one panel tab during a simulation. Docker inspection is the independent source for restart counts of the current container.

## Run tests

Use Python 3.13 in a project virtual environment. On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

On Linux, use `.venv/bin/python` in place of the Windows virtual environment interpreter. The tests cover HTTP routes, the simulation flag and request guards, duplicate crash requests, metric units, unlimited limits, and missing cgroup data. The integration procedure above exercises a real process exit.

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
