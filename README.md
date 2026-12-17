# MedTech Integration Platform

> **Disclaimer.** Educational project for learning and practising systems engineering, built on public standards (IEC 60601-1-8, HL7 FHIR, MQTT, Yocto, PhysioNet 2019, Synthea) with synthetic data only. Not a clinical device.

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

## Prior art and inspiration

This is an educational, illustrative platform with synthetic data only. It assembles published practice and does not claim clinical validity. Thresholds, risk bands and model constants are demo values.

- **Shared message formats and copying them into other repos:** versioned JSON Schemas with breaking-change checks ([Buf breaking](https://buf.build/docs/breaking/)), copies checked against an exact checksum ([OpenSSF Scorecard](https://github.com/ossf/scorecard/blob/main/docs/checks.md)), release notices via [repository_dispatch](https://github.com/peter-evans/repository-dispatch/blob/v2.1.0/README.md), machine-readable async APIs ([AsyncAPI](https://github.com/asyncapi/spec)).
- **Automated checks before merging:** [required status checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), a [single aggregate check](https://jakewharton.com/fan-in-to-a-single-required-github-action/), [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/config.html) and [Bandit](https://bandit.readthedocs.io/en/1.7.8/man/bandit.html) gates.
- **Multi-repo coordination:** a top-level repo that locks every component, as in [AGL's repo manifest](https://git.automotivelinux.org/AGL/AGL-repo/tree/default.xml?h=4.99.4), [Zephyr west](https://docs.zephyrproject.org/west/latest/manifest.html) and [kas](https://kas.readthedocs.io/en/latest/userguide/project-configuration.html); UI locked to a version in the backend as in [Home Assistant](https://github.com/home-assistant/core/blob/dev/homeassistant/components/frontend/manifest.json); [submodule pin bumps by Action](https://devblogs.microsoft.com/ise/git-submodules-and-dependencies/).
- **Yocto distro and software parts list:** a layer-owned distro on Poky ([Yocto custom distribution](https://docs.yoctoproject.org/dev-manual/custom-distribution.html), [AGL poky-agl.conf](https://git.automotivelinux.org/AGL/meta-agl/tree/meta-agl-distro/conf/distro/poky-agl.conf?h=3.99.1)), TFLite in an image ([meta-tensorflow-lite](https://github.com/NobuoTsukamoto/meta-tensorflow-lite/blob/main/doc/tensorflow-lite-minimal.md)), SPDX from the build ([Yocto SBOM guide](https://docs.yoctoproject.org/scarthgap/dev-manual/sbom.html)). Reference device stacks: [Eclipse Leda](https://github.com/eclipse-leda), [Mender](https://docs.mender.io/system-updates-yocto-project/overview), [open-balena](https://github.com/balena-io/open-balena).
- **Locked-down services that do not run as root and watchdog timers:** [systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html), [systemd-analyze security](https://man.archlinux.org/man/systemd-analyze.1.en.txt), [systemd credentials](https://systemd.io/CREDENTIALS/), [sd_watchdog_enabled(3)](https://www.man7.org/linux/man-pages/man3/sd_watchdog_enabled.3.html), the [Linux watchdog API](https://docs.kernel.org/watchdog/watchdog-api.html), [Zephyr task watchdog](https://docs.zephyrproject.org/latest/services/task_wdt/index.html).
- **Per-service MQTT logins, topic permissions with one writer per topic, and topic names:** [Mosquitto ACL file](https://mosquitto.org/documentation/plugins/acl-file/), [dynamic security defaults](https://mosquitto.org/documentation/dynamic-security/), the [single-writer principle](https://mechanical-sympathy.blogspot.com/2011/09/single-writer-principle.html), [Sparkplug B namespace](https://hivemq.com/blog/understanding-mqtt-topic-namespace-iiot), [Homie](https://homieiot.github.io/specification).
- **On-device sepsis scoring and edge-to-cloud split:** [SepAl](https://arxiv.org/abs/2408.08316v1), [edge-fog-cloud health monitoring](https://pmc.ncbi.nlm.nih.gov/articles/PMC9693494/), [HealthFog](https://arxiv.org/pdf/1911.06633).
- **Risk tiers:** High/Medium/Low groups as in [CHARTwatch](https://pmc.ncbi.nlm.nih.gov/articles/PMC9483018/). The 30/70 cut-offs are illustrative.
- **Clinician UI:** [server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html), [OpenICE](https://mdpnp.github.io/docs/1_overview.html).
- **Clinical definitions and data:** [Sepsis-3](https://pmc.ncbi.nlm.nih.gov/articles/4968574) (qSOFA), [PhysioNet/CinC 2019](https://physionet.org/content/challenge-2019/1.0.0/), [FHIR vital signs](https://www.hl7.org/fhir/observation-vitalsigns.html), [Synthea](https://github.com/synthetichealth/synthea/wiki/DPG).
- **Architecture records:** [Nygard ADR format](https://faq.arc42.org/questions/C-9-3/).

## License

Apache-2.0. See [LICENSE](LICENSE).
