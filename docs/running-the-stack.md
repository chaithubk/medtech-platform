# Running the stack

Moved from the root README. Every way to start, watch and stop the platform.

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
docker logs -f mqtt-broker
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
| `1883` | MQTT broker (`mqtt-broker`), on localhost only |
| `8080` | Clinician dashboard (clinician-ui) |

#### Acknowledge alarms

Nobody can acknowledge an alarm on the dashboard until you add a user. This asks for a PIN of 6 to 12 digits:

```bash
docker exec -it clinician-ui python3 -m clinician_ui.auth nurse-01 /tmp/users.json
```

Use a code, not a name. Users are lost when the container is recreated. Reload the dashboard page to see the sign-in button.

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
docker compose logs -f broker
docker compose logs -f vitals-publisher
docker compose logs -f edge-analytics
docker compose logs -f clinician-ui
```

### Stop All Services

```bash
docker compose down
```

