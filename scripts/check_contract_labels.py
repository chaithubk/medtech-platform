#!/usr/bin/env python3
"""Fail when the grouped service images disagree on contract MAJOR (ADR 0003).

Reads the `# cd-managed` images from docker-compose.yml, pulls each, and compares the
`org.medtech.contract.version` label. An image released before the label existed has no
label: reported as a warning, or an error with --strict.

    python3 scripts/check_contract_labels.py [--compose docker-compose.yml] [--strict]
"""

import argparse
import re
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

LABEL = "org.medtech.contract.version"
IMAGE_RE = re.compile(r"^\s*image:\s*(\S+)\s*#\s*cd-managed\b")
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def managed_images(compose_text: str) -> List[str]:
    return [m.group(1) for line in compose_text.splitlines() if (m := IMAGE_RE.match(line))]


def evaluate(labels: Dict[str, Optional[str]], strict: bool = False) -> Tuple[List[str], List[str]]:
    """Return (errors, warnings) for {image: label or None}."""
    errors: List[str] = []
    warnings: List[str] = []
    majors: Dict[str, str] = {}
    for image, value in labels.items():
        if value is None or value == "":
            (errors if strict else warnings).append(f"{image}: no {LABEL} label")
        elif not SEMVER_RE.match(value):
            errors.append(f"{image}: {LABEL}={value!r} is not MAJOR.MINOR.PATCH")
        else:
            majors[image] = value.split(".")[0]
    if len(set(majors.values())) > 1:
        detail = ", ".join(f"{image} -> {labels[image]}" for image in majors)
        errors.append(f"contract MAJOR differs across images: {detail}")
    return errors, warnings


def read_label(image: str) -> Optional[str]:
    subprocess.run(["docker", "pull", "-q", image], check=True, stdout=subprocess.DEVNULL)
    fmt = '{{ index .Config.Labels "%s" }}' % LABEL
    out = subprocess.run(
        ["docker", "inspect", "--format", fmt, image], check=True, capture_output=True, text=True
    ).stdout.strip()
    return None if out in ("", "<no value>") else out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--compose", default="docker-compose.yml")
    parser.add_argument("--strict", action="store_true", help="a missing label is an error")
    args = parser.parse_args()

    with open(args.compose, encoding="utf-8") as fh:
        images = managed_images(fh.read())
    if not images:
        print(f"No '# cd-managed' images in {args.compose}", file=sys.stderr)
        return 1
    labels = {image: read_label(image) for image in images}
    errors, warnings = evaluate(labels, args.strict)
    for image, value in labels.items():
        print(f"{image}: {value or '(no label)'}")
    for message in warnings:
        print(f"warning: {message}")
    for message in errors:
        print(f"error: {message}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
