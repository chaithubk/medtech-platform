#!/usr/bin/env python3
"""Fail when the pinned service images and the device disagree on Python or numpy.

The device runs every service on its own python3 and python3-numpy, so a service image
on another Python minor or numpy major puts Compose and E2E on a runtime the device does
not have. Versions come from the SPDX SBOMs attached to the releases: one per
`# cd-managed` image in docker-compose.yml, and the qemuarm64 image SBOM of the latest
device-os release. A difference passes only when runtime-drift.toml allows exactly that
pair and names an open device-os issue.

    python3 scripts/check_runtime_drift.py [--compose docker-compose.yml] [--allow runtime-drift.toml]

GH_TOKEN (or GITHUB_TOKEN), if set, is sent to api.github.com only.
"""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from typing import Dict, List, Mapping, Optional, Tuple

OWNER = "chaithubk"
DEVICE_REPO = "medtech-device-os"
DEVICE_SBOM_RE = re.compile(r"^core-image-medtech-qemuarm64-v[\d.]+(?:-rc\d+)?\.spdx\.tar\.zst$")
IMAGE_RE = re.compile(r"^\s*image:\s*ghcr\.io/([^/\s]+)/([^:\s]+):(\S+)\s*#\s*cd-managed\b")
ISSUE_RE = re.compile(rf"^{OWNER}/{DEVICE_REPO}#(\d+)$")
# How much of a version has to match: Python changes its C API and bytecode every minor
# release, numpy its ABI and behaviour at a major release.
PACKAGES = {"python": 2, "numpy": 1}
# Device package that ships each runtime.
DEVICE_PACKAGES = {"python": "python3-core", "numpy": "python3-numpy"}

Versions = Dict[str, Optional[str]]


def managed_images(compose_text: str) -> List[Tuple[str, str]]:
    """(service repo, tag) for each `# cd-managed` image."""
    found = []
    for line in compose_text.splitlines():
        m = IMAGE_RE.match(line)
        if m:
            if m.group(1) != OWNER:
                raise ValueError(f"{m.group(0).strip()}: not an image of {OWNER}")
            found.append((m.group(2), m.group(3)))
    return found


def level(package: str, version: str) -> str:
    """The part of ``version`` that has to match: 3.12.16 -> 3.12, 1.26.4 -> 1."""
    parts = version.split(".")
    if len(parts) < PACKAGES[package] or not all(p.isdigit() for p in parts[: PACKAGES[package]]):
        raise ValueError(f"{package} version {version!r} is not numeric")
    return ".".join(parts[: PACKAGES[package]])


def service_versions(sbom: Mapping) -> Versions:
    """Python and numpy in a service image SBOM (Syft SPDX). numpy is None if absent."""
    found: Dict[str, set] = {"python": set(), "numpy": set()}
    for pkg in sbom.get("packages", []):
        purls = [r["referenceLocator"] for r in pkg.get("externalRefs", []) if r.get("referenceType") == "purl"]
        for purl in purls:
            for name, prefix in (("python", "pkg:generic/python@"), ("numpy", "pkg:pypi/numpy@")):
                if purl.startswith(prefix):
                    found[name].add(purl[len(prefix) :].split("?")[0])
    result: Versions = {}
    for name, versions in found.items():
        if len(versions) > 1:
            raise ValueError(f"more than one {name} in the image: {sorted(versions)}")
        result[name] = next(iter(versions), None)
    if result["python"] is None:
        raise ValueError("no Python interpreter in the image SBOM")
    return result


def device_versions(docs: Mapping[str, Mapping]) -> Versions:
    """Python and numpy that the device image contains, from its SPDX documents by file name."""
    images = [d for d in docs.values() if any(p["SPDXID"].startswith("SPDXRef-Image-") for p in d.get("packages", []))]
    if len(images) != 1:
        raise ValueError(f"expected one image document in the device SBOM, found {len(images)}")
    contained = {
        r["relatedSpdxElement"].split(":")[0].removeprefix("DocumentRef-")
        for r in images[0].get("relationships", [])
        if r.get("relationshipType") == "CONTAINS" and r["relatedSpdxElement"].startswith("DocumentRef-")
    }
    result: Versions = {}
    for name, package in DEVICE_PACKAGES.items():
        if package not in contained:
            raise ValueError(f"the device image does not contain {package}")
        doc = docs.get(f"{package}.spdx.json")
        versions = {p.get("versionInfo") for p in (doc or {}).get("packages", []) if p.get("name") == package}
        if len(versions) != 1 or None in versions:
            raise ValueError(f"no single version for {package} in the device SBOM")
        result[name] = versions.pop()
    return result


def load_allowed(text: str) -> List[Dict[str, object]]:
    """Entries of runtime-drift.toml, checked for the fields compare() needs."""
    entries = tomllib.loads(text).get("allow", [])
    for i, entry in enumerate(entries, 1):
        missing = {"package", "device", "service", "services", "issue", "reason"} - entry.keys()
        if missing:
            raise ValueError(f"runtime-drift.toml entry {i}: missing {', '.join(sorted(missing))}")
        if entry["package"] not in PACKAGES:
            raise ValueError(f"runtime-drift.toml entry {i}: unknown package {entry['package']!r}")
        if not ISSUE_RE.match(str(entry["issue"])):
            raise ValueError(f"runtime-drift.toml entry {i}: issue must be {OWNER}/{DEVICE_REPO}#<number>")
    return entries


def compare(
    services: Mapping[str, Versions],
    device: Versions,
    allowed: List[Dict[str, object]],
    open_issues: Mapping[str, bool],
) -> Tuple[List[str], List[str]]:
    """Return (errors, notes). Every drift needs an allow entry with an open issue."""
    errors: List[str] = []
    notes: List[str] = []
    used = set()
    for service, versions in services.items():
        for package in PACKAGES:
            version = versions.get(package)
            if version is None:
                continue  # the service does not use it
            have, want = level(package, version), level(package, str(device[package]))
            if have == want:
                notes.append(f"{service}: {package} {version} matches the device ({device[package]})")
                continue
            drift = f"{service}: {package} {version} on the image, {device[package]} on the device"
            match = next(
                (
                    i
                    for i, e in enumerate(allowed)
                    if e["package"] == package
                    and str(e["device"]) == want
                    and str(e["service"]) == have
                    and service in e["services"]  # type: ignore[operator]
                ),
                None,
            )
            if match is None:
                errors.append(f"{drift}; not allowed in runtime-drift.toml")
                continue
            used.add(match)
            issue = str(allowed[match]["issue"])
            if not open_issues.get(issue, False):
                errors.append(f"{drift}; allowed by {issue}, which is closed")
            else:
                notes.append(f"{drift}; allowed until {issue} closes")
    for i, entry in enumerate(allowed):
        if i not in used:
            notes.append(
                f"runtime-drift.toml: {entry['package']} {entry['service']} vs device {entry['device']} "
                "matches no image now; delete it once it is no longer expected"
            )
    return errors, notes


# ── GitHub ───────────────────────────────────────────────────────────────────
def _get(url: str) -> bytes:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "medtech-platform-ci"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as resp:
        return resp.read()


def _download(repo: str, tag: str, name: str) -> bytes:
    return _get(f"https://github.com/{OWNER}/{repo}/releases/download/{tag}/{name}")


def fetch_service(repo: str, tag: str) -> Versions:
    return service_versions(json.loads(_download(repo, tag, f"{repo}-{tag}.spdx.json")))


def fetch_device() -> Tuple[str, Versions]:
    """Tag and runtimes of the latest device-os release, checked against its SHA256SUMS."""
    release = json.loads(_get(f"https://api.github.com/repos/{OWNER}/{DEVICE_REPO}/releases/latest"))
    tag = release["tag_name"]
    names = [a["name"] for a in release["assets"] if DEVICE_SBOM_RE.match(a["name"])]
    if len(names) != 1:
        raise ValueError(f"{DEVICE_REPO} {tag}: expected one qemuarm64 SPDX archive, found {names}")
    archive = _download(DEVICE_REPO, tag, names[0])
    sums = {}
    for line in _download(DEVICE_REPO, tag, "SHA256SUMS").decode().splitlines():
        digest, _, name = line.partition("  ")
        sums[name] = digest
    if sums.get(names[0]) != hashlib.sha256(archive).hexdigest():
        raise ValueError(f"{DEVICE_REPO} {tag}: {names[0]} does not match SHA256SUMS")
    tar = subprocess.run(["zstd", "-dc"], input=archive, capture_output=True, check=True).stdout
    docs = {}
    with tarfile.open(fileobj=io.BytesIO(tar)) as members:
        for member in members:
            if member.isfile() and member.name.endswith(".spdx.json"):
                docs[os.path.basename(member.name)] = json.load(members.extractfile(member))  # type: ignore[arg-type]
    return tag, device_versions(docs)


def open_state(issue: str) -> bool:
    number = ISSUE_RE.match(issue).group(1)  # type: ignore[union-attr]
    data = json.loads(_get(f"https://api.github.com/repos/{OWNER}/{DEVICE_REPO}/issues/{number}"))
    return data["state"] == "open"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--compose", default="docker-compose.yml")
    parser.add_argument("--allow", default="runtime-drift.toml")
    args = parser.parse_args()

    with open(args.compose, encoding="utf-8") as fh:
        images = managed_images(fh.read())
    with open(args.allow, encoding="utf-8") as fh:
        allowed = load_allowed(fh.read())
    if not images:
        print(f"::error::no cd-managed images in {args.compose}")
        return 1

    tag, device = fetch_device()
    print(f"{DEVICE_REPO} {tag}: python {device['python']}, numpy {device['numpy']}")
    services = {}
    for repo, image_tag in images:
        services[repo.removeprefix("medtech-")] = versions = fetch_service(repo, image_tag)
        print(f"{repo} {image_tag}: python {versions['python']}, numpy {versions['numpy'] or '-'}")
    issues = {str(e["issue"]) for e in allowed}
    errors, notes = compare(services, device, allowed, {i: open_state(i) for i in issues})
    for note in notes:
        print(note)
    for error in errors:
        print(f"::error::{error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
