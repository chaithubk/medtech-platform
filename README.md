# MedTech Integration Platform

> Educational project for learning and practising systems engineering, built on public standards. All vitals in the running system are synthetic. The sepsis model is trained offline on [public, de-identified patient records](https://github.com/chaithubk/medtech-edge-analytics/blob/main/docs/real-patient-evaluation.md). Not a clinical device.

Runs the whole sepsis-detection demo as one stack: simulated vitals, an edge model that scores sepsis risk, and a clinician dashboard. It also holds the end-to-end tests.

```
Vitals Publisher (MQTT broker + generator)
    ↓ medtech/vitals/latest
Edge Analytics (sepsis detection)
    ↓ medtech/predictions/sepsis
Clinician UI (web dashboard)
```

| Service | What it does |
|---|---|
| [medtech-vitals-publisher](https://github.com/chaithubk/medtech-vitals-publisher) | Generates vital signs and publishes them over MQTT |
| [medtech-edge-analytics](https://github.com/chaithubk/medtech-edge-analytics) | TensorFlow Lite sepsis risk model |
| [medtech-clinician-ui](https://github.com/chaithubk/medtech-clinician-ui) | Web dashboard for clinicians |

## Quick start

Needs Docker with Compose. No clone required:

```bash
docker run -d --name medtech-platform \
  -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/chaithubk/medtech-platform:latest up -d
```

The Docker socket mount is required because the image starts the other containers on your host. The wrapper container exits once they are running.

Or clone it and use Compose:

```bash
git clone --recurse-submodules git@github.com:chaithubk/medtech-platform.git
cd medtech-platform
docker compose pull && docker compose up
```

| Port | Service |
|------|---------|
| `1883` | MQTT broker, on localhost only, with the device's accounts and ACL |
| `8080` | Clinician dashboard: http://localhost:8080 |

Stop with `docker compose down`.

## More documentation

| Topic | Where |
|---|---|
| Logs, status, cleanup, building from source | [docs/running-the-stack.md](docs/running-the-stack.md) |
| MQTT Explorer, updating submodules, repo layout, Compose files | [docs/development.md](docs/development.md) |
| Alarm requirements, their tests and what is not covered | [docs/alarm-traceability.md](docs/alarm-traceability.md) |
| All seven repos, platform compared with device-os, what is automated | [docs/platform-overview.md](docs/platform-overview.md) |
| How contract and image bumps are automated | [docs/auto-bump.md](docs/auto-bump.md) |
| Troubleshooting and releasing | [docs/troubleshooting.md](docs/troubleshooting.md), [docs/releasing.md](docs/releasing.md) |
| Program, project and AI context | [docs/program-context.md](docs/program-context.md), [docs/project-context.md](docs/project-context.md), [docs/ai-context.md](docs/ai-context.md) |

## Prior art and inspiration

This is an educational platform built on published practice, with illustrative thresholds and no claim of clinical validity. Main influences:

- Versioned JSON Schemas with breaking-change checks, and exact-checksum copies of shared contracts.
- Required status checks and a single aggregate CI gate before merging.
- A top-level repo that locks every component version, as in AGL, Zephyr west and kas.
- Yocto custom distro, SPDX SBOM from the build, and device stacks like Eclipse Leda and Mender.
- Locked-down systemd services, watchdogs, and one-writer-per-topic MQTT permissions in Mosquitto.
- Clinical definitions and data: Sepsis-3, PhysioNet/CinC 2019, FHIR vital signs, Synthea.

Full list with links: [docs/prior-art.md](docs/prior-art.md).

## License

Apache-2.0. See [LICENSE](LICENSE).
