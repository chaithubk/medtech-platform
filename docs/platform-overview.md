# Platform overview

Seven repositories form one system: five build the parts, [`medtech-platform`](https://github.com/chaithubk/medtech-platform) tests them together, and [`medtech-device-os`](https://github.com/chaithubk/medtech-device-os) ships them as a device image.

- **Automation opens a PR for every routine version update** and tests it.
- **A maintainer merges each PR and starts each release.**
- **Versions move in one direction:** contract, services, platform, device.

Every diagram and table on this page uses the same marks: ⚙️ GitHub Actions, 👤 maintainer, 🔀 automation opens the PR and a maintainer merges it.

| To see | Go to |
|---|---|
| What each repo is for | [The seven repos](#the-seven-repos) |
| How a change reaches the device | [From a contract release to a device release](#from-a-contract-release-to-a-device-release) |
| What needs a maintainer | [Automated and manual work](#automated-and-manual-work) |
| When each workflow runs | [GitHub Actions in this repo](#github-actions-in-this-repo) |

Version numbers are not listed here. See `docker-compose.yml` for the services and each repo's Releases page for the rest.

## The seven repos

```mermaid
flowchart TB
    contract["<b>telemetry-contract</b><br/>JSON message schemas"]
    services["<b>Services</b><br/>vitals-publisher: vitals<br/>edge-analytics: risk, alarms<br/>clinician-ui: screen"]
    cloud["<b>telemetry-cloud</b><br/>stores device telemetry"]
    platform["<b>medtech-platform</b><br/>tests the services together"]
    device["<b>medtech-device-os</b><br/>ships the device image"]

    contract --> services
    contract --> cloud
    services --> platform
    platform --> device

    classDef part fill:#f3f4f6,stroke:#6b7280,color:#111827
    classDef system fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#111827
    class contract,services,cloud part
    class platform,device system
```

Each arrow is a 🔀 PR that carries a version to the next repo. Green: the two repos that put the system together. They also test against a cloud release, and the cloud tests against a platform release.

### Who talks to whom

At runtime the services talk only over MQTT, with one writer per topic. The broker's [access list](https://github.com/chaithubk/medtech-device-os/blob/main/yocto/meta-medtech/recipes-support/mosquitto/files/medtech.acl) enforces this on the device and in the Compose stack.

| Topic | Written by | Read by |
|---|---|---|
| `medtech/vitals/latest` | vitals-publisher | edge-analytics, clinician-ui, cloud bridge |
| `medtech/predictions/sepsis` | edge-analytics | clinician-ui, cloud bridge |
| `medtech/predictions/status` | edge-analytics | clinician-ui |
| `medtech/alarms/state` | edge-analytics | clinician-ui |
| `medtech/alarms/events` | edge-analytics | cloud bridge |
| `medtech/alarms/ack` | clinician-ui | edge-analytics |

The cloud bridge runs on the device and sends its three topics one way to `telemetry-cloud`.

## Platform and device-os compared

`medtech-platform` answers "do these service versions work together?" in minutes. `medtech-device-os` answers "do they work on the device?" with a full operating system image.

| | `medtech-platform` | `medtech-device-os` |
|---|---|---|
| Purpose | Integration and whole-system tests | The product image |
| How services run | Docker Compose containers | systemd services on Yocto |
| How services arrive | Released GHCR images, plus submodules for source builds | Source, fetched at the `SRCREV` in each recipe |
| Python and libraries | From each service's container image | From the Yocto release, so versions can differ within an allowed list |
| MQTT broker | Mosquitto container with the device's configuration and access rules | Mosquitto on the device, with one account per service |
| Main tests | `@smoke` scenarios on released images, fault and user scenarios on the source build | QEMU boot and smoke, fault scenarios, device to cloud |
| Release output | Container image, `docker-compose.yml`, SPDX SBOM, package list | QEMU bundle, Raspberry Pi 4 SD card image, SPDX SBOMs, build provenance |

`device-os` reads only the version numbers from platform `main` and builds the services from their own source. The platform therefore tests a set of versions first, and the device gets the same set.

Two CI checks in this repo keep the stacks alike. They compare it with the latest `device-os` release:

- **Broker parity** fails when the broker configuration or access rules differ.
- **Runtime drift** fails when Python or NumPy differ in a way that [`runtime-drift.toml`](../runtime-drift.toml) does not allow.

No check compares the service versions themselves.

## From a contract release to a device release

```mermaid
flowchart TB
    subgraph A["1 · Contract and services"]
        direction TB
        a1["👤 Release the contract"] --> a2["⚙️ Update PRs open in<br/>the services and cloud"]
        a2 --> a3["👤 Merge, then release<br/>each service"]
    end
    subgraph B["2 · medtech-platform"]
        direction TB
        b1["⚙️ Sync Images<br/>opens the image PR"] --> b2["⚙️ CI tests the<br/>services together"]
        b2 --> b3["👤 Merge"]
    end
    subgraph C["3 · Platform release"]
        direction TB
        c1["⚙️ Submodule and<br/>contract PR opens"] --> c2["👤 Merge, then<br/>start Release"]
    end
    subgraph D["3 · Device release"]
        direction TB
        d1["⚙️ Update versions<br/>opens the PR"] --> d2["⚙️ CI builds and<br/>tests the image"]
        d2 --> d3["👤 Merge, then<br/>start Release"]
        d3 --> d4["👤 Approve publishing"]
    end
    A --> B
    B --> C
    B --> D

    classDef auto fill:#dbeafe,stroke:#2563eb,color:#111827
    classDef maintainer fill:#fef3c7,stroke:#d97706,stroke-width:2px,color:#111827
    classDef group fill:transparent,stroke:#9ca3af
    class a2,b1,b2,c1,d1,d2 auto
    class a1,a3,b3,c2,d3,d4 maintainer
    class A,B,C,D group
```

A service fix without a contract change starts at "release each service".

- **To move a release on now,** run Sync Images here, then Update versions in `device-os` after the merge. Otherwise they run on weekdays at 08:00 and 10:00 UTC, and GitHub can start scheduled runs hours late.
- **Submodules follow `main`,** so their PR can include commits after the released tag.
- **The merge is the maintainer's gate.** `CI Status` is the only required check, no approving review is required, and no workflow turns on auto-merge.
- **Milestones take a different path.** See [Test a milestone candidate first](releasing.md#test-a-milestone-candidate-first).

Each step, its token and the contract label check are described in [auto-bump.md](auto-bump.md).

### Other versions

| 🔀 Version | Repo | Opened by | When |
|---|---|---|---|
| `telemetry-cloud` release used in tests | `platform`, `device-os` | Dependabot | Weekdays |
| `medtech-platform` release used in tests | `telemetry-cloud` | Dependabot | Weekdays |
| Alpine base image | `platform` | Dependabot | Monthly |
| Yocto layers | `device-os` | Update versions | Monthly |
| GitHub Actions | All seven | Dependabot | Monthly |

## Automated and manual work

| Task | `medtech-platform` | `medtech-device-os` |
|---|---|---|
| **Test** | | |
| Lint and security checks on a PR | ⚙️ | ⚙️ |
| System tests on a PR | ⚙️ every PR | ⚙️ when the image is affected |
| Broker rules and runtimes match the device | ⚙️ every PR | None, checked from the platform |
| Re-test of `main` | ⚙️ daily | ⚙️ every 3 days, from scratch monthly |
| Vulnerability scan, report only | ⚙️ each PR and release, daily for released images | ⚙️ nightly |
| **Update** | | |
| Service versions | 🔀 | 🔀 follows platform `main` |
| Contract pin | 🔀 in the submodule PR | 🔀 in the service PR |
| Cloud test version, GitHub Actions | 🔀 | 🔀 |
| Base system | 🔀 Alpine image | 🔀 Yocto layers |
| **Release** | | |
| Merge PRs | 👤 | 👤 |
| Start it and choose the version bump | 👤 | 👤 |
| Build, test, release notes, SPDX SBOM | ⚙️ | ⚙️ |
| Publish | ⚙️ | 👤 approves, then ⚙️ |
| Signed build provenance | None | ⚙️ |

### What stays manual, and why

A contributor can prepare the contract, recipe and Yocto changes in a PR. A maintainer reviews and merges it.

| 👤 Maintainer action | Why a bump PR cannot do it |
|---|---|
| Merge PRs | The project rule, and the only manual gate on a change |
| Start a release and choose the version bump | Needs judgment on impact and timing |
| Approve `device-os` publishing | Deliberate sign-off on the product image |
| Handle a breaking contract change | Service code must change, and all services must move together |
| Test a milestone before release | A maintainer chooses which unreleased commits to test |
| Adapt recipes to a new dependency, setting or MQTT topic | A version number does not say what the service needs |
| Move to a new Yocto series | Needs compatibility work |
| Review vulnerability scan results | A maintainer decides whether each one applies |
| Test on a real Raspberry Pi 4 | Needs the hardware |
| Create and renew `CD_PAT` | Only the account owner can issue the token |

## GitHub Actions in this repo

| Workflow | When (UTC) | What it does and why |
|---|---|---|
| [CI](../.github/workflows/ci.yml) | Every PR, push to `main` except docs, daily 02:00 | Lints, then tests the released images and the source build. Holds `CI Status` |
| [Sync Images](../.github/workflows/cd-sync-images.yml) | Weekdays 08:00, and when a `cd/bump-*` PR merges | Opens the image and submodule bump PRs |
| [Release](../.github/workflows/release.yml) | By hand | Tests the published image before it creates the tag and GitHub Release and moves `:latest` |
| [Vulnerability scan](../.github/workflows/vulnerability-scan.yml) | Daily 05:00 | Scans the released images of five repos and keeps one issue with what to fix |
| [Dependabot](../.github/dependabot.yml) | Weekdays for the cloud version, monthly for the rest | Opens PRs for the cloud version, GitHub Actions and the Alpine image |

All four workflows can also be started by hand. For `device-os`, see its [automation overview](https://github.com/chaithubk/medtech-device-os/blob/main/docs/maintainers/automation-overview.md).
