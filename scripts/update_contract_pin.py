#!/usr/bin/env python3
"""Pin the telemetry contract that the submodules pin.

Sets tag, commit and SHA-256 values in contracts/contract-pin.json. Changes nothing when
the tag is already the same. Fails when the submodules disagree, because then no single
contract can be tested. Used by .github/workflows/cd-sync-images.yml.

    python3 scripts/update_contract_pin.py [--root .]
"""

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

from check_contract_pins import PIN_FILES, REPOS, collect, evaluate

PIN = PIN_FILES[0]


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.read()


def update(root: Path, fetch=download) -> str:
    """Return what changed, or an empty string."""
    tags, errors = collect(root, REPOS[1:])
    errors += evaluate(tags)
    if errors:
        raise SystemExit("\n".join(errors))

    path = root / PIN
    pin = json.loads(path.read_text(encoding="utf-8"))
    service = json.loads((root / REPOS[1] / PIN).read_text(encoding="utf-8"))
    if pin["tag"] == service["tag"]:
        return ""

    change = f"{pin['tag']} -> {service['tag']}"
    base = f"https://raw.githubusercontent.com/{pin['contract_repo']}/{service['commit_sha']}"
    pin.update(tag=service["tag"], commit_sha=service["commit_sha"])
    pin["sha256"] = {name: hashlib.sha256(fetch(f"{base}/{name}")).hexdigest() for name in pin["schemas"].values()}
    path.write_text(json.dumps(pin, indent=2) + "\n", encoding="utf-8")
    return change


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    print(update(Path(parser.parse_args().root)) or "contract pin is current", file=sys.stdout)
