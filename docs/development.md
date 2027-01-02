# Development notes

Moved from the root README. Monitoring with MQTT Explorer, updating submodules, repository layout and the two Compose files.

## Testing with MQTT Explorer

The broker runs the device's `mosquitto.conf` and ACL, so there is no anonymous access.
The `clinician-ui` account reads `medtech/#` and writes only alarm acknowledgements.
Each stack gets new random passwords; read this one with:

```bash
docker exec mqtt-broker cat /var/lib/medtech/mqtt/clinician-ui.pw
```

1. Install: https://mqtt-explorer.com/
2. Connect to: localhost:1883, user `clinician-ui`, the password above
3. Subscribe to: medtech/#
4. See real-time data flow

`docker compose down --volumes` deletes the accounts; the next `up` creates new ones.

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

