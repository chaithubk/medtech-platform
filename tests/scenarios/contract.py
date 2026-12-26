"""Message schemas, read from medtech-telemetry-contract at the commit in contract-pin.json.

This repo keeps no copy. Each schema is downloaded once into .contract-schemas/<commit>/,
which git ignores. A file is used only if its SHA-256 is the one in the pin, so keep
"sha256" there in step with "commit_sha".
"""

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import jsonschema

REPO = Path(__file__).parents[2]
PIN = json.loads((REPO / "contracts" / "contract-pin.json").read_text(encoding="utf-8"))
VERSION = PIN["tag"].removeprefix("v")
CACHE = REPO / ".contract-schemas"
RETRY_DELAYS_S = (2, 5, 10, 20)


def _download(url):
    for delay in (*RETRY_DELAYS_S, None):
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                return resp.read()
        except OSError as exc:
            missing = isinstance(exc, urllib.error.HTTPError) and exc.code == 404
            if missing or delay is None:
                hint = "check commit_sha and schemas in contract-pin.json" if missing else "GitHub is not reachable"
                raise RuntimeError(f"cannot download contract schema {url}: {exc} ({hint})") from exc
            time.sleep(delay)


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def schema(topic):
    """The pinned schema of a topic."""
    name = PIN["schemas"][topic]
    path = CACHE / PIN["commit_sha"] / name
    expected = PIN["sha256"][name]
    if not path.is_file() or _sha256(path.read_bytes()) != expected:
        content = _download(f"https://raw.githubusercontent.com/{PIN['contract_repo']}/{PIN['commit_sha']}/{name}")
        actual = _sha256(content)
        if actual != expected:
            raise RuntimeError(f"{name}: SHA-256 {actual} is not the pinned {expected}")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        partial.write_bytes(content)
        os.replace(partial, path)  # an interrupted download never looks complete
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_all():
    for topic in PIN["schemas"]:
        schema(topic)


def contract_errors(topic, payload):
    """Why a payload breaks the pinned schema of its topic; empty if it does not."""
    errors = jsonschema.Draft7Validator(schema(topic)).iter_errors(payload)
    return [f"{topic} {'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors]
