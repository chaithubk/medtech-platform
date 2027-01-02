"""Unit tests for scripts/check_broker_parity.py. No network."""

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_broker_parity as parity  # noqa: E402

DEVICE_CONF = """# device broker
listener 1883 127.0.0.1
allow_anonymous false
password_file /var/lib/medtech/mqtt/passwd
acl_file /var/lib/medtech/mqtt/acl
persistence false
log_dest syslog
log_type error
"""
DEVICE_ACL = """user vitals-publisher
topic write medtech/vitals/#
"""
DEVICE = {"mosquitto-conf": DEVICE_CONF, "medtech-acl": DEVICE_ACL}
COMPOSE = {
    "mosquitto-conf": DEVICE_CONF.replace("listener 1883 127.0.0.1", "listener 1883").replace(
        "log_dest syslog", "log_dest stdout"
    ),
    "medtech-acl": DEVICE_ACL,
}


def test_the_two_allowed_changes_pass():
    assert parity.compare(COMPOSE, DEVICE) == []


@pytest.mark.parametrize(
    "name,change",
    [
        ("mosquitto-conf", ("allow_anonymous false", "allow_anonymous true")),
        ("mosquitto-conf", ("acl_file /var/lib/medtech/mqtt/acl\n", "")),
        ("medtech-acl", ("medtech/vitals/#", "medtech/#")),
    ],
)
def test_any_other_change_fails(name, change):
    compose = {**COMPOSE, name: COMPOSE[name].replace(*change)}
    assert parity.compare(compose, DEVICE) == [
        f"configs.{name} differs from device-os {parity.FILES[name]}"
    ]


def test_a_device_listener_change_is_reported():
    device = {**DEVICE, "mosquitto-conf": DEVICE_CONF.replace("listener 1883 127.0.0.1", "listener 8883 127.0.0.1")}
    errors = parity.compare(COMPOSE, device)
    assert any("expected one line 'listener 1883 127.0.0.1'" in e for e in errors)


@pytest.mark.parametrize("path", ["docker-compose.yml", "tests/scenarios/docker-compose.yml"])
def test_repository_compose_files_have_the_broker_configs(path):
    configs = parity.compose_configs((ROOT / path).read_text(encoding="utf-8"))
    conf = configs["mosquitto-conf"].splitlines()
    assert "allow_anonymous false" in conf and "listener 1883" in conf
    assert "user vitals-publisher" in configs["medtech-acl"].splitlines()


def test_both_compose_files_carry_the_same_configs():
    shipped, scenarios = (
        yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["configs"]
        for path in ("docker-compose.yml", "tests/scenarios/docker-compose.yml")
    )
    for name in ("mosquitto-conf", "medtech-acl", "mqtt-provision"):
        assert shipped[name] == scenarios[name], name
