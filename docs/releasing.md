# Releasing the MedTech Platform

Platform releases are driven by two GitHub Actions workflows that must be run **in order**.  
No manual version editing is required — the pipelines handle all version bumping, changelog generation, and tagging.

---

## Test a milestone candidate first

A candidate is a set of service commits, not a tag. The service `Release` workflows publish
no image for a pre-release, and an `-rc` tag would break their next version calculation.

1. Open a draft PR that points the submodules at the candidate commits. If cloud changed, replace the
   image tag in [`tests/scenarios/cloud/docker-compose.yml`](../tests/scenarios/cloud/docker-compose.yml) with its commit.
2. The **E2E tests** CI job builds those commits and runs the `@smoke` scenarios
   ([`features/shipped_stack.feature`](../tests/scenarios/features/shipped_stack.feature))
   on the shipped compose file, then the other scenarios: start-up, recovery and upgrade faults, and the behaviour users
   see, written as Given/When/Then in
   [`features/whole_system.feature`](../tests/scenarios/features/whole_system.feature).
   Locally: `tests/scenarios/smoke.sh` on a running stack, and `tests/scenarios/run.sh`.
   The `@smoke` scenarios also run on the released images: in every PR (**Release verification**) and after a release.
3. If a service needs a fix, merge it there, move the submodule and let CI run again.
4. When CI is green, release each changed service from the tested commit: its `main` must
   still point at that commit. Then bump the image tags in the same PR and merge it.

---

## Prerequisites

Before triggering a release, each component service must have its own GitHub Release published in its own repo (`medtech-vitals-publisher`, `medtech-edge-analytics`, `medtech-clinician-ui`).  
The platform `docker-compose.yml` must reference a real semver tag (e.g. `v1.2.3`) for every service — **not `:latest`**.  
The CD sync workflow (Step 1 below) handles the transition from `:latest` to a pinned version automatically.

---

## Step 1 — Run the CD Sync workflow

**Workflow:** `CD — Sync GHCR Images`  
**File:** [`.github/workflows/cd-sync-images.yml`](../.github/workflows/cd-sync-images.yml)

1. Go to **Actions → CD — Sync GHCR Images → Run workflow**.
2. Leave *Dry run* unchecked (or check it first to preview what would change without opening PRs).
3. Click **Run workflow**.

What it does:
- Queries the GitHub Releases API for each service repo.
- Compares the latest published release tag against what is currently pinned in `docker-compose.yml`.
- Opens **one** PR that bumps every out-of-date service together, so the whole stack is verified at the new versions:

  ```
  chore(cd): bump images — vitals-publisher v3.0.0, edge-analytics v3.0.0
  ```

  The PR updates the image lines in `docker-compose.yml` and triggers **Release verification** automatically.
- If a new release's image is not in GHCR yet, no PR is opened; the next run retries, so the stack is never half-bumped.

4. Review and **merge the bump PR** once CI is green.

After the bump PR is merged `docker-compose.yml` will look like:

```yaml
image: ghcr.io/chaithubk/medtech-vitals-publisher:v1.2.3  # cd-managed
image: ghcr.io/chaithubk/medtech-edge-analytics:v2.0.1    # cd-managed
image: ghcr.io/chaithubk/medtech-clinician-ui:v1.5.0      # cd-managed
```

---

## Step 2 — Run the Release workflow

**Workflow:** `Release`  
**File:** [`.github/workflows/release.yml`](../.github/workflows/release.yml)

1. Go to **Actions → Release → Run workflow**.
2. Fill in the inputs:

   | Input | Description | Default |
   |---|---|---|
   | `bump_type` | `patch` / `minor` / `major` — follows semver | `patch` |
   | `custom_version` | Override to an exact version e.g. `2.0.0` (optional) | *(empty)* |
   | `prerelease` | Mark the GitHub Release as a pre-release | `false` |

3. Click **Run workflow**.

### What the Release workflow does

| Job | Purpose |
|---|---|
| `validate-components` | Reads `docker-compose.yml`, rejects any service still on `:latest`, and verifies every pinned GHCR image is pullable. Outputs the three component versions for the release notes. |
| `plan` | Runs on `main` only. Computes the next semver tag (or uses `custom_version`), writes the [release notes](#release-notes) with the component versions, and appends the submodule snapshot. |
| `publish-image` | Builds the platform image and pushes it under its version tag. |
| `release-verification` | Runs the `@smoke` scenarios on the published image, then writes its SPDX 2.2 SBOM. |
| `vulnerability-report` | Lists the known vulnerabilities in the published image that have a fix. Report only: the release does not wait for it. |
| `release` | Creates the Git tag and the GitHub Release with `docker-compose.yml` and the SBOM attached, then points `:latest` at the verified image. Does not run if verification failed. A pre-release has no image, so it runs straight after `plan` and attaches no SBOM. |

### Release notes

All medtech repos publish the same layout: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
sections, filled from [Conventional Commits](https://www.conventionalcommits.org/en/1.0.0/) by
[git-cliff](https://git-cliff.org). The title is `Release vX.Y.Z`. The body starts with the
version and date and ends with a comparison link.

| Commit | Section |
|---|---|
| `!` after the type, or a `BREAKING CHANGE:` footer | Breaking changes, with the footer text |
| `feat` | Added |
| `perf`, `refactor`, `revert` | Changed |
| `fix` | Fixed |
| scope `security` on `feat`, `fix`, `perf`, `refactor` | Security |
| scope `deps`, or a Dependabot bump | Dependencies |
| `docs` | Documentation |
| `build`, `chore`, `ci`, `style`, `test`, and fixes scoped `ci`, `cd`, `test`, `e2e` or `smoke` | Maintenance |
| anything else | Other |

- The [`release-notes`](../.github/actions/release-notes/action.yml) action and its `cliff.toml`
  are the same in every repo except the contract. Change them in all repos together.
- medtech-telemetry-contract writes its `CHANGELOG.md` by hand, because each entry needs a
  compatibility class and migration steps. Its release copies that entry.
- To preview, install `git-cliff` and run:

```bash
GITHUB_REPOSITORY=chaithubk/medtech-platform \
  git-cliff --config .github/actions/release-notes/cliff.toml --unreleased --tag v1.2.3
```

### SBOM

Each release has `medtech-platform-<version>.spdx.json` attached. It lists every package in
the platform image and the image digest, for audit tools and scanners. The same list for people is
`medtech-platform-<version>.packages.txt`. The service images it starts are not in it. The
[`generate-sbom`](../.github/actions/generate-sbom/action.yml) action writes it and also runs
in every PR (**Release verification**, artifact `platform-sbom`).

```bash
gh release download v1.2.3 --repo chaithubk/medtech-platform --pattern '*.packages.txt'
```

CI then checks the SBOM for known vulnerabilities with Grype (`.github/actions/scan-sbom`), including
the Alpine packages. A release does the same for the published image.
The fixes to make are listed on the **Summary** page of the run, and in the artifact `vulnerability-report`
of a release. It reports only and blocks nothing. To change that, see `vulnerability-report` in `release.yml`.

New vulnerabilities also turn up after a release. [`vulnerability-scan.yml`](../.github/workflows/vulnerability-scan.yml)
scans the latest released image of every repo each day at 05:00 UTC. It keeps one issue here, labelled
`vulnerability-scan` and assigned to the repository owner, with the critical and high ones that have a fix.
New ones arrive as a comment, so GitHub sends a notification only when there is something new.

### Version bump rules

- `patch` → `v1.2.3` becomes `v1.2.4`
- `minor` → `v1.2.3` becomes `v1.3.0`
- `major` → `v1.2.3` becomes `v2.0.0`
- `custom_version` → used exactly as specified (must be greater than the previous tag)

The resolved version must always be **strictly greater** than the previous platform tag — the workflow will fail otherwise.

---

## Why the release fails if services are on `:latest`

The `validate-components` job intentionally blocks a release when any service image is unversioned:

```
Error: medtech-vitals-publisher is still pinned to :latest
       — run the cd-sync workflow and merge the bump PR first.
```

This ensures every platform release has a traceable, immutable Bill of Materials. A release with `:latest` images could silently bundle a different binary on every `docker compose pull`.

---

## Release checklist

```
[ ] All three service repos have published GitHub Releases for their latest changes
[ ] CD Sync workflow has been run
[ ] All bump PRs from CD Sync are merged and CI is green on main
[ ] docker-compose.yml has semver tags for all three services (not :latest)
[ ] Release workflow triggered with correct bump_type
[ ] GitHub Release published with correct tag, release notes and SBOM
```

---

## Hotfix / out-of-band release

If only one service needs a hotfix:

1. Publish a patch release in that service's own repo.
2. Run the CD Sync workflow — it opens a single bump PR containing the affected service.
3. Merge the bump PR.
4. Trigger the Release workflow with `bump_type=patch`.

---

## Updating the base image digest (Dockerfile)

The root `Dockerfile` pins `alpine:3.21` by digest for reproducibility. When a new Alpine 3.21 patch is released and you want to adopt it:

```bash
docker pull alpine:3.21
docker inspect alpine:3.21 --format '{{index .RepoDigests 0}}'
# → alpine@sha256:<new-digest>
```

Update `Dockerfile` line 1 with the new digest, commit, and open a PR before the next release.
