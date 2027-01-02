# Automatic contract and image bumps

A contract release is propagated to the services by workflows that open pull requests. This page describes what each step does and which token it uses.

```mermaid
flowchart TD
    A[Contract release tagged vX.Y.Z] --> B[notify-consumers-on-release dispatches contract-release-published]
    B --> C[Consumer vendor workflow opens a vendor PR]
    C --> D[CI Status runs on the PR]
    D --> E[Vendor PR merged]
    E --> F[Consumer Release workflow publishes a GitHub Release and GHCR image]
    F --> G[cd-sync-images detects the new release]
    G --> H[One cd/bump PR for all services with new releases]
    H --> I[CI Status and Release verification]
    I --> J[Bump PR merged]
    J --> K[Submodule bump PR once all images are current]
```

## Steps

1. **Release and dispatch.** The contract repo's Release workflow creates the tag and GitHub Release, then `notify-consumers-on-release.yml` sends a `contract-release-published` dispatch (authenticated with `CD_PAT`) carrying the tag to vitals-publisher, edge-analytics, clinician-ui and telemetry-cloud.
2. **Vendor PR.** In each consumer, `vendor-telemetry-contract.yml` fetches the contract files at that tag's commit, updates the pin (`contract-pin.json`) and opens `chore/vendor-telemetry-contract-<tag>`. `contract-drift-check.yml` runs the same workflow weekly and on demand when the pin is behind the latest tag, in case a dispatch is missed.
3. **CI.** The bot PR runs the repo's normal checks, including the required `CI Status`.
4. **Image release.** After the vendor PR merges, a consumer's Release workflow publishes a GitHub Release and a GHCR image. Cloud vendors test fixtures only and is not part of the Compose stack.
5. **Platform bump.** `cd-sync-images.yml` here runs daily, on demand, and when a `cd/bump-*` PR merges. It compares each service's latest release with the tag in `docker-compose.yml` and opens a single `cd/bump-images-<date>` PR that bumps every service with a newer release, so a breaking contract change is tested across the whole stack in one PR. If a new release's image is not in GHCR yet it opens nothing and retries on the next run. Only one image bump PR is open at a time. When all three images are current it opens a submodule pointer PR, which also moves `contracts/contract-pin.json` to the contract the submodules pin. Services must each have released the new contract before the PR can be complete; the vendor PRs in step 2 are what trigger those releases. Details: [releasing.md](releasing.md).

## Cloud version and base image

Dependabot opens these pull requests, and their CI starts without a token:

- **Cloud version:** checked every weekday. The scenarios build the release named in `tests/scenarios/cloud/docker-compose.yml`.
- **Alpine base image:** checked monthly. **Release verification** builds the image and runs its Compose check. The `Dockerfile` sets minimum package versions, so a new Alpine version brings its own.

## Token

A PR opened with the default `GITHUB_TOKEN` does not start `pull_request` workflows, so `CI Status` would never run on it. The bots therefore use one personal access token with contents and pull-requests write, stored under the same name everywhere:

| Where | Secret name |
|---|---|
| medtech-telemetry-contract, publisher, edge, UI, cloud and this repo | `CD_PAT` |

Each workflow falls back to `GITHUB_TOKEN` if the secret is unset, so it still runs but the opened PR gets no CI.

## Contract label check (ADR 0003)

`scripts/check_contract_labels.py` (CI job `Contract labels`, part of `CI Status`) pulls the
`# cd-managed` images in `docker-compose.yml` and compares their
`org.medtech.contract.version` labels. Different contract MAJORs fail the check. A missing
label (image released before the label existed) only warns; run with `--strict` once every
service has released with the label. A contract MAJOR change is a service MAJOR bump, so the
grouped bump PR must move all services together. This job is separate from
`cd-sync-images.yml`.

## Runtime drift check (device-os #135)

`scripts/check_runtime_drift.py` (CI job `Runtime drift`, part of `CI Status`) reads the
Python and numpy versions from the SPDX SBOM of each `# cd-managed` image release and from
the qemuarm64 SBOM of the latest device-os release, verified against its `SHA256SUMS`.
Python must match at MAJOR.MINOR and numpy at MAJOR, because Python changes its C API every
minor release and numpy its ABI at a major one.

Any other pair fails unless `runtime-drift.toml`, at the repository root, has an entry for
exactly that package, device version, image version and service. Each entry names an open
device-os issue and gives the reason. An image bump that opens a new gap therefore fails its
own PR, and the nightly run fails if a device release changes Python or numpy.

When it fails:

- **`not allowed in runtime-drift.toml`:** the image or the device moved. Align them, or add
  an entry that names the device-os issue that will close the gap.
- **`which is closed`:** the issue that allowed the gap is closed, but the gap is still there.
  Reopen the issue or align the runtimes; do not point the entry at another issue to pass.
- **`matches no image now`** (a note, not a failure): delete the entry once no image is
  expected to need it.

## Broker parity check

`scripts/check_broker_parity.py` (CI job `Broker parity`, part of `CI Status`) compares the
broker configs in `docker-compose.yml` and `tests/scenarios/docker-compose.yml` with the
files of the latest device-os release (`recipes-support/mosquitto/files`). `medtech.acl`
must be identical. `mosquitto.conf` may differ in two lines only: `listener 1883`, because
the services are other containers, and `log_dest stdout`. When a device release changes
either file, copy the change into both Compose files.
