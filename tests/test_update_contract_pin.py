import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_contract_pin as ucp  # noqa: E402

PLATFORM_PIN = json.loads((ROOT / ucp.PIN).read_text())


@pytest.fixture
def tree(tmp_path):
    """The real platform pin, and services that pin v99.0.0."""
    for repo in ucp.REPOS:
        path = tmp_path / repo / ucp.PIN
        path.parent.mkdir(parents=True)
        pin = PLATFORM_PIN if repo == "." else {"tag": "v99.0.0", "commit_sha": "a" * 40}
        path.write_text(json.dumps(pin, indent=2) + "\n")
    return tmp_path


def _write_services(tree, tag, repos=ucp.REPOS[1:]):
    for repo in repos:
        (tree / repo / ucp.PIN).write_text(json.dumps({"tag": tag, "commit_sha": "b" * 40}))


def test_follows_the_submodules(tree):
    assert ucp.update(tree, lambda url: url.encode()) == f"{PLATFORM_PIN['tag']} -> v99.0.0"
    pin = json.loads((tree / ucp.PIN).read_text())
    assert (pin["tag"], pin["commit_sha"]) == ("v99.0.0", "a" * 40)
    assert pin["schemas"] == PLATFORM_PIN["schemas"]
    vitals = "schemas/vitals/vitals.schema.json"
    url = f"https://raw.githubusercontent.com/{pin['contract_repo']}/{'a' * 40}/{vitals}"
    assert pin["sha256"][vitals] == hashlib.sha256(url.encode()).hexdigest()


def test_same_tag_changes_nothing(tree):
    _write_services(tree, PLATFORM_PIN["tag"])
    before = (tree / ucp.PIN).read_text()
    assert ucp.update(tree, None) == ""
    assert (tree / ucp.PIN).read_text() == before


def test_fails_when_services_disagree(tree):
    _write_services(tree, "v98.0.0", ucp.REPOS[1:2])
    with pytest.raises(SystemExit, match="contract pins differ"):
        ucp.update(tree, None)
