import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pins", ROOT / "scripts" / "check_contract_pins.py")
pins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pins)


def _write(root: Path, rel: str, data: dict) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


PIN, VITALS_PIN, PREDICTIONS_PIN = pins.PIN_FILES
SERVICES = pins.REPOS[1:]


def _tree(root: Path) -> None:
    for repo in pins.REPOS:
        _write(root, f"{repo}/{PIN}", {"tag": "v3.0.1"})


def _result(root: Path):
    tags, errors = pins.collect(root)
    return errors + pins.evaluate(tags)


def test_agreeing_pins_pass(tmp_path):
    _tree(tmp_path)
    assert _result(tmp_path) == []


@pytest.mark.parametrize("service", SERVICES)
def test_one_diverging_pin_fails(tmp_path, service):
    _tree(tmp_path)
    _write(tmp_path, f"{service}/{PIN}", {"tag": "v2.2.0"})
    assert _result(tmp_path)


@pytest.mark.parametrize("tag, ok", [("v3.0.1", True), ("v2.2.0", False)])
def test_a_service_may_still_use_the_old_place(tmp_path, tag, ok):
    _tree(tmp_path)
    (tmp_path / SERVICES[0] / PIN).unlink()
    _write(tmp_path, f"{SERVICES[0]}/{VITALS_PIN}", {"tag": tag})
    assert (_result(tmp_path) == []) is ok


def test_a_leftover_old_pin_is_checked(tmp_path):
    _tree(tmp_path)
    _write(tmp_path, f"{SERVICES[1]}/{PREDICTIONS_PIN}", {"tag": "v2.2.0"})
    assert _result(tmp_path)


def test_nested_predictions_tag_is_checked(tmp_path):
    _tree(tmp_path)
    _write(tmp_path, f"{SERVICES[2]}/{PIN}", {"tag": "v3.0.1", "predictions": {"tag": "v2.2.0"}})
    assert _result(tmp_path)


@pytest.mark.parametrize("repo", pins.REPOS)
def test_a_repo_without_a_pin_fails(tmp_path, repo):
    _tree(tmp_path)
    (tmp_path / repo / PIN).unlink()
    assert _result(tmp_path) == [f"{repo}: no contract pin, expected {PIN}"]


def test_the_platform_pin_is_read():
    tags, errors = pins.collect(ROOT, ["."])
    assert not errors and tags[PIN].startswith("v")
