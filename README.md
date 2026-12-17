# MedTech Integration Platform

> **Disclaimer.** Personal, independent, educational project built on public standards (IEC 60601-1-8, HL7 FHIR, MQTT, Yocto, PhysioNet 2019, Synthea). It uses synthetic data only, was built on personal time and equipment, is not a clinical device, and is not affiliated with any employer.

Complete integration of three repositories for real-time sepsis detection and clinical dashboard.

## Program Context

This repository is the Docker-based orchestration and simulation platform for the MedTech program.

### Context files
- [AI Context](docs/ai-context.md)
- [Program Context](docs/program-context.md)
- [Project Context](docs/project-context.md)

These files describe the platform/simulation role, the shared telemetry contract, and the current program direction.

## Services

- **medtech-vitals-publisher** (Python) - Generates/publishes vital signs via MQTT
- **medtech-edge-analytics** (Python) - TensorFlow Lite sepsis detection model
- **medtech-clinician-ui** (Python) - Web dashboard for clinicians, served on http://localhost:8080

## Quick Start

### Prerequisites
- Docker & Docker Compose
- Git with SSH configured
- MQTT Explorer (optional, for monitoring)

### Run from GHCR (no clone required)

The published platform image bundles the compose manifest and entrypoint CLI.
Use detached mode for published-image operation:

```bash
# Detached — stack runs in the background
docker run -d --name medtech-platform \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest up -d
```

> Detached mode starts the service containers on the host and then exits.
> The `medtech-platform` wrapper container is not expected to stay running.

> **Note:** `-v /var/run/docker.sock:/var/run/docker.sock` is required.
> The platform image orchestrates sibling containers and therefore needs
> access to the host Docker daemon. Without it the container will print a
> clear error with the corrected command and exit.

To simplify repeated commands, define a local shell alias once:

```bash
alias medtech='docker run --rm -i -v /var/run/docker.sock:/var/run/docker.sock ghcr.io/chaithubk/medtech-platform:latest'
```

Then use:

```bash
medtech up -d
medtech ps
medtech logs -f
medtech down
```

#### Operator subcommands

```bash
# Tail all service logs
docker run --rm -it \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest logs -f

# Follow mode defaults to --tail=50 unless you set --tail explicitly
# (override default with LOG_TAIL_LINES env var)
docker run --rm -it \
  -e LOG_TAIL_LINES=200 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest logs -f

# Check service status
docker run --rm -it \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest ps

# Pull the latest pinned images
docker run --rm -it \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest pull

# Stop and remove the stack
docker run --rm -it \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest down

# Validate the bundled compose file
docker run --rm -it \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest config
```

#### Individual container logs (published image, detached mode)

```bash
# Follow each runtime container directly
docker logs -f vitals-publisher
docker logs -f edge-analytics
docker logs -f clinician-ui
```

#### Cleanup and fresh restart (published image)

```bash
# 1) Stop and remove the running service stack
docker run --rm -it \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest down

# 2) Remove any old wrapper container (safe if it does not exist)
docker rm -f medtech-platform 2>/dev/null || true

# 3) Pull the latest platform wrapper image
docker pull ghcr.io/chaithubk/medtech-platform:latest

# 4) Start fresh in detached mode
docker run -d --name medtech-platform \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest up -d
```

#### Platform ports

| Port | Service |
|------|---------|
| `1883` | MQTT broker (vitals-publisher) |
| `8080` | Clinician dashboard (clinician-ui) |

### Clone with Submodules

```bash
git clone --recurse-submodules git@github.com:chaithubk/medtech-platform.git
cd medtech-platform
```

### Run Integrated System (after cloning)

```bash
# Start all services (foreground)
docker compose up

# Or pull pre-built images first
docker compose pull
docker compose up
```

### Build from Source (local development)

```bash
# Build images from local submodule source and start
docker compose -f docker-compose.yml -f docker-compose.build.yml up --build
```

### View Logs

```bash
# All services (after docker compose up)
docker compose logs -f

# Individual service
docker compose logs -f vitals-publisher
docker compose logs -f edge-analytics
docker compose logs -f clinician-ui
```

### Stop All Services

```bash
docker compose down
```

## Architecture

```
Vitals Publisher (MQTT Broker + Generator)
    ↓ medtech/vitals/latest
    
Edge Analytics (Sepsis Detection)
    ↓ medtech/predictions/sepsis
    
Clinician UI (web dashboard, http://localhost:8080)
```

## Testing with MQTT Explorer

1. Install: https://mqtt-explorer.com/
2. Connect to: localhost:1883
3. Subscribe to: medtech/#
4. See real-time data flow

## Updating Submodules

```
# Update all submodules to latest
git submodule update --remote

# Update specific submodule
cd medtech-vitals-publisher
git pull origin main
cd ..
git add medtech-vitals-publisher
git commit -m "chore: update vitals-publisher"
git push origin main
```

## Repository Structure

```
medtech-platform/
├── .git/
├── .gitmodules
├── docker-compose.yml
├── docker-compose.build.yml
├── docker/
│   └── entrypoint.sh          (container entrypoint CLI)
├── Dockerfile
├── README.md
├── .gitignore
│
├── medtech-vitals-publisher/     (Submodule)
├── medtech-clinician-ui/         (Submodule)
└── medtech-edge-analytics/       (Submodule)
```

## Docker Compose Files Explained

The platform uses two Docker Compose files for different scenarios:

- **docker-compose.yml**
  - **Purpose:** Main manifest for production, CI, and integration testing.
  - **Behavior:** Pins all services to pre-built images from GHCR (GitHub Container Registry).
  - **Usage:**
    - To run the latest validated platform stack:
      ```bash
      docker compose pull
      docker compose up
      ```
    - No local build or source code is required.

- **docker-compose.build.yml**
  - **Purpose:** Local development override for building images from source.
  - **Behavior:** Replaces image references with build instructions for each service, so you can build from the local submodule source code.
  - **Usage:**
    - To build and run all services from local source:
      ```bash
      docker compose -f docker-compose.yml -f docker-compose.build.yml up --build
      ```
    - Useful for development and testing changes before publishing images.

> **Note:**
> - `docker-compose.yml` is always used as the base file.
> - `docker-compose.build.yml` is only needed for local development. It is not used in CI or production.

## License

Apache-2.0. See [LICENSE](LICENSE).
