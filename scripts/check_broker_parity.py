#!/usr/bin/env python3
"""Fail when the Compose broker config drifts from the device's.

docker-compose.yml (the shipped stack) and tests/scenarios/docker-compose.yml (the fault
scenarios) carry the device-os broker files as Compose configs. In each, the ACL must be
byte-identical to medtech.acl of the latest device-os release, and mosquitto.conf must
equal the device's except for the lines in COMPOSE_CHANGES.

    python3 scripts/check_broker_parity.py [--compose FILE ...]

GH_TOKEN (or GITHUB_TOKEN), if set, is sent to api.github.com only.
"""

import argparse
import json
import os
import sys
import urllib.request
from typing import List, Mapping

import yaml

OWNER = "chaithubk"
DEVICE_REPO = "medtech-device-os"
DEVICE_DIR = "yocto/meta-medtech/recipes-support/mosquitto/files"
# Compose config name -> device-os file.
FILES = {"medtech-acl": "medtech.acl", "mosquitto-conf": "mosquitto.conf"}
# The only lines Compose may change, device line -> Compose line.
COMPOSE_CHANGES = {
    "mosquitto-conf": {
        # The services are other containers; the host port is still published on loopback only.
        "listener 1883 127.0.0.1": "listener 1883",
        # No syslog in the container.
        "log_dest syslog": "log_dest stdout",
    }
}


def compose_configs(compose_text: str) -> Mapping[str, str]:
    configs = yaml.safe_load(compose_text).get("configs", {})
    return {name: configs.get(name, {}).get("content", "") for name in FILES}


def compare(compose: Mapping[str, str], device: Mapping[str, str]) -> List[str]:
    """Errors for every way the Compose configs differ from the device files."""
    errors = []
    for name, filename in FILES.items():
        lines = device[name].splitlines()
        for old, new in COMPOSE_CHANGES.get(name, {}).items():
            if lines.count(old) != 1:
                errors.append(f"{filename}: expected one line {old!r} on the device; update COMPOSE_CHANGES")
            lines = [new if line == old else line for line in lines]
        expected = "\n".join(lines) + ("\n" if device[name].endswith("\n") else "")
        if compose.get(name, "") != expected:
            errors.append(f"configs.{name} differs from device-os {filename}")
    return errors


def _get(url: str) -> bytes:
    headers = {"User-Agent": "medtech-platform-ci"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as resp:
        return resp.read()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--compose", action="append", help="default: both Compose files above")
    args = parser.parse_args()
    files = args.compose or ["docker-compose.yml", "tests/scenarios/docker-compose.yml"]

    tag = json.loads(_get(f"https://api.github.com/repos/{OWNER}/{DEVICE_REPO}/releases/latest"))["tag_name"]
    device = {
        name: _get(f"https://raw.githubusercontent.com/{OWNER}/{DEVICE_REPO}/{tag}/{DEVICE_DIR}/{filename}").decode()
        for name, filename in FILES.items()
    }
    errors = []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            found = compare(compose_configs(fh.read()), device)
        errors += [f"{path}: {error}" for error in found]
        if not found:
            print(f"{path}: broker config matches {DEVICE_REPO} {tag} ({', '.join(FILES.values())})")
    for error in errors:
        print(f"::error::{error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
