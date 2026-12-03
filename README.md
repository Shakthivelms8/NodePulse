# NodePulse

[![GitHub Actions status](https://github.com/Shakthivelms8/NodePulse/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Shakthivelms8/NodePulse/actions/workflows/ci.yml)

## 1. Overview

NodePulse monitors Docker container resources and demonstrates automatic recovery from a real application crash. It uses Python, FastAPI, Uvicorn, and a plain JavaScript dashboard.

## 2. Features

- Container CPU and memory monitoring, plus usage of the filesystem backing the container root.
- Live dashboard with five-second updates.
- HTTP health endpoint.
- Automatic crash recovery through Docker.
- Interactive Resilience Control Panel with recovery timing.
- Docker packaging and automated CI/CD through GitHub Actions and GHCR.

## 3. Prerequisites

- Docker Engine with Linux container support.
- Git and Docker Compose for source deployment only.

Run the commands below in a Linux shell. If you run standalone Docker Engine inside WSL2, keep an Ubuntu terminal open while using NodePulse.

## 4. Quick Start

Choose one option. Both use port 8080 on localhost.

### Option A · Deploy from GitHub with Docker Compose

1. Clone the release and start it.

   ```sh
   git clone --branch v1.0.0 https://github.com/Shakthivelms8/NodePulse.git
   cd NodePulse
   docker compose up -d --build --wait
   ```

2. Open the [dashboard](http://127.0.0.1:8080/).

### Option B · Deploy the published GHCR image

1. Pull and start the versioned image.

   ```sh
   docker pull ghcr.io/shakthivelms8/nodepulse:v1.0.0
   docker run -d --name nodepulse-image --restart unless-stopped \
     -p 127.0.0.1:8080:8080 --cpus 0.5 --memory 128m \
     --cap-drop ALL --security-opt no-new-privileges:true \
     --log-driver json-file --log-opt max-size=5m --log-opt max-file=3 \
     ghcr.io/shakthivelms8/nodepulse:v1.0.0
   ```

2. Open the [dashboard](http://127.0.0.1:8080/) once the container is healthy. Check its status with `docker ps --filter name=nodepulse-image`.

## 5. Test Automatic Crash Recovery

Crash simulation is disabled by default. Enable it only for controlled local testing.

1. **Enable simulation** using the command for your deployment.

   **Compose** (from the cloned directory)

   ```sh
   ENABLE_CRASH_SIMULATION=true docker compose up -d --wait
   ```

   **GHCR image**

   ```sh
   docker stop nodepulse-image
   docker rm nodepulse-image
   docker run -d --name nodepulse-image --restart unless-stopped \
     -p 127.0.0.1:8080:8080 --cpus 0.5 --memory 128m \
     --cap-drop ALL --security-opt no-new-privileges:true \
     --log-driver json-file --log-opt max-size=5m --log-opt max-file=3 \
     -e ENABLE_CRASH_SIMULATION=true ghcr.io/shakthivelms8/nodepulse:v1.0.0
   ```

2. Open the [Resilience Control Panel](http://127.0.0.1:8080/admin). Wait until it shows the app is available and uptime is at least 10 seconds. Record the restart count before testing.

   **Compose**

   ```sh
   docker inspect --format '{{.RestartCount}}' "$(docker compose ps -q nodepulse)"
   ```

   **GHCR image**

   ```sh
   docker inspect --format '{{.RestartCount}}' nodepulse-image
   ```

3. Click **Simulate Application Crash**, then **Confirm crash**. The application process really exits, and Docker restarts the container automatically.
4. Wait for the panel to report recovery and show a new instance ID.
5. Run the same restart-count command again. The count should increase by one.
6. **Disable simulation.** For Compose, run the command below. For the GHCR image, use the [stop commands](#8-stop-the-application), then repeat Option B to start it with simulation off.

   ```sh
   ENABLE_CRASH_SIMULATION=false docker compose up -d --wait
   ```

## 6. API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Resource dashboard |
| GET | `/health` | HTTP health probe |
| GET | `/api/metrics` | Latest CPU, memory, and filesystem measurements |
| GET | `/api/info` | Version, instance ID, hostname, and uptime |
| GET | `/admin` | Resilience Control Panel |
| GET | `/api/admin/config` | Local simulation settings |
| POST | `/api/admin/crash` | Trigger an authorized local simulation when enabled |

## 7. Validation Results

- All three automated tests passed. GitHub Actions passed on [main](https://github.com/Shakthivelms8/NodePulse/actions/runs/47136433456) and the [v1.0.0 tag](https://github.com/Shakthivelms8/NodePulse/actions/runs/47136800290).
- A fresh GitHub clone and an anonymous GHCR pull both passed deployment and crash recovery checks. Docker restarted the same container and increased its restart count from 0 to 1 in both tests.
- During the WSL2 retest, the browser confirmed recovery in **2.62 seconds**. Docker marked the container healthy **5.83 seconds after exit**.
- A local `docker stats` snapshot measured **33.27 MiB** of container memory against a 128 MiB limit.

See [technical notes](docs/operations.md) for architecture, troubleshooting, and detailed measurements.

## 8. Stop the Application

**Compose** (from the cloned directory)

```sh
docker compose down
```

**GHCR image**

```sh
docker stop nodepulse-image
docker rm nodepulse-image
```

## 9. Limitations

- CPU and memory readings require cgroup v2. Disk readings describe the backing filesystem.
- If WSL2 stops, Docker and NodePulse become unavailable until Ubuntu starts again.
- Recovery history is stored in the browser and covers that browser’s simulations. Use Docker inspection for the container restart count.
- Docker health checks detect an unhealthy container. The restart policy acts when the primary process exits. A single container can be briefly unavailable during recovery.
