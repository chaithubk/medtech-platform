import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pins", ROOT / "scripts" / "check_contract_pins.py")
pins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pins)


def _write(root: Path, rel: str, data: dict) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _tree(root: Path, **overrides) -> None:
    for rel in pins.PIN_FILES[:3] + pins.PIN_FILES[4:]:
        _write(root, rel, {"tag": overrides.get(rel, "v3.0.1")})


def test_agreeing_pins_pass(tmp_path):
    _tree(tmp_path)
    tags, errors = pins.collect(tmp_path)
    assert not errors and not pins.evaluate(tags)


def test_one_diverging_pin_fails(tmp_path):
    _tree(tmp_path, **{pins.PIN_FILES[2]: "v2.2.0"})
    tags, _ = pins.collect(tmp_path)
    assert pins.evaluate(tags)


def test_legacy_edge_predictions_pin_is_checked(tmp_path):
    _tree(tmp_path)
    _write(tmp_path, pins.PIN_FILES[3], {"tag": "v2.2.0"})
    tags, _ = pins.collect(tmp_path)
    assert pins.evaluate(tags)


def test_nested_predictions_tag_is_checked(tmp_path):
    _tree(tmp_path)
    _write(tmp_path, pins.PIN_FILES[4], {"tag": "v3.0.1", "predictions": {"tag": "v2.2.0"}})
    tags, _ = pins.collect(tmp_path)
    assert pins.evaluate(tags)


def test_missing_required_pin_is_an_error(tmp_path):
    _, errors = pins.collect(tmp_path)
    assert errors


def test_repo_pins_are_read():
    tags, _ = pins.collect(ROOT, [pins.PIN_FILES[0]])
    assert tags[pins.PIN_FILES[0]].startswith("v")
