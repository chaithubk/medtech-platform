import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("labels", ROOT / "scripts" / "check_contract_labels.py")
labels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(labels)


def test_managed_images_come_from_the_compose_file():
    images = labels.managed_images((ROOT / "docker-compose.yml").read_text())
    assert len(images) == 3 and all(i.startswith("ghcr.io/chaithubk/medtech-") for i in images)


@pytest.mark.parametrize(
    "found, strict, errors, warnings",
    [
        ({"a": "3.0.0", "b": "3.1.2", "c": "3.0.0"}, True, 0, 0),
        ({"a": "3.0.0", "b": "2.9.0"}, False, 1, 0),
        ({"a": "3.0.0", "b": None}, False, 0, 1),
        ({"a": "3.0.0", "b": None}, True, 1, 0),
        ({"a": "v3.0.0"}, False, 1, 0),
    ],
)
def test_evaluate(found, strict, errors, warnings):
    got_errors, got_warnings = labels.evaluate(found, strict)
    assert (len(got_errors), len(got_warnings)) == (errors, warnings)
