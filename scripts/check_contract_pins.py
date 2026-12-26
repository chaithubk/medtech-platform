#!/usr/bin/env python3
"""Fail when the platform and its submodules pin different contract versions.

The telemetry contract is one versioned unit (vitals and predictions are tagged
together), so every consumer must resolve to the same tag. Collects the tag from
every pin file found in this repo and in each submodule, including a nested
``predictions`` pin, and errors if more than one distinct tag is found or if a
repo has no pin at all.

    python3 scripts/check_contract_pins.py [--root .]
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPOS = [".", "medtech-vitals-publisher", "medtech-edge-analytics", "medtech-clinician-ui"]
# The first is the standard place; services released before it use one of the others.
PIN_FILES = [
    "contracts/contract-pin.json",
    "contracts/vitals/contract-pin.json",
    "contracts/predictions/contract-pin.json",
]


def collect(root: Path, repos: List[str] = REPOS) -> Tuple[Dict[str, str], List[str]]:
    """Return ({source: tag}, errors)."""
    tags: Dict[str, str] = {}
    errors: List[str] = []
    for repo in repos:
        found = [path for path in (root / repo / rel for rel in PIN_FILES) if path.is_file()]
        if not found:
            errors.append(f"{repo}: no contract pin, expected {PIN_FILES[0]}")
        for path in found:
            source = path.relative_to(root).as_posix()
            data = json.loads(path.read_text(encoding="utf-8"))
            tag = str(data.get("tag") or "").strip()
            if not tag:
                errors.append(f"{source}: no 'tag'")
                continue
            tags[source] = tag
            nested = data.get("predictions")
            if isinstance(nested, dict) and nested.get("tag"):
                tags[f"{source}#predictions"] = str(nested["tag"]).strip()
    return tags, errors


def evaluate(tags: Dict[str, str]) -> List[str]:
    if len(set(tags.values())) > 1:
        return ["contract pins differ: " + ", ".join(f"{k} -> {v}" for k, v in sorted(tags.items()))]
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    tags, errors = collect(Path(args.root))
    errors += evaluate(tags)
    for source, tag in sorted(tags.items()):
        print(f"{tag:10} {source}")
    for err in errors:
        print(f"::error::{err}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
