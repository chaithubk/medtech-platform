#!/usr/bin/env python3
"""Fail when the platform and its submodules pin different contract versions.

The telemetry contract is one versioned unit (vitals and predictions are tagged
together), so every consumer must resolve to the same tag. Collects the tag from
this repo's pin and from each submodule's pin, including any nested or legacy
per-schema ``predictions`` pin, and errors if more than one distinct tag is found.

    python3 scripts/check_contract_pins.py [--root .]
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

PIN_FILES = [
    "contracts/predictions/contract-pin.json",
    "medtech-vitals-publisher/contracts/vitals/contract-pin.json",
    "medtech-edge-analytics/contracts/vitals/contract-pin.json",
    "medtech-edge-analytics/contracts/predictions/contract-pin.json",
    "medtech-clinician-ui/contracts/contract-pin.json",
]


def collect(root: Path, files: List[str] = PIN_FILES) -> Tuple[Dict[str, str], List[str]]:
    """Return ({source: tag}, missing_required). Optional legacy files may be absent."""
    tags: Dict[str, str] = {}
    errors: List[str] = []
    optional = {"medtech-edge-analytics/contracts/predictions/contract-pin.json"}
    for rel in files:
        path = root / rel
        if not path.is_file():
            if rel not in optional:
                errors.append(f"{rel}: missing")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        tag = str(data.get("tag") or "").strip()
        if not tag:
            errors.append(f"{rel}: no 'tag'")
            continue
        tags[rel] = tag
        nested = data.get("predictions")
        if isinstance(nested, dict) and nested.get("tag"):
            tags[f"{rel}#predictions"] = str(nested["tag"]).strip()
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
