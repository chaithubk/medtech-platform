import pytest

from harness import Bus, compose, mqtt_password, start_postgres


def pytest_configure(config):
    config.addinivalue_line("markers", "smoke: runs on the shipped docker-compose.yml, see smoke.sh")


@pytest.fixture(scope="session")
def stack():
    """Edge, UI and the previous cloud API are up; the broker is not."""
    start_postgres()
    compose("up", "-d", "edge", "ui", "cloud-prev")


@pytest.fixture(scope="session")
def bus(stack):
    # Reads everything as clinician-ui and sends vitals as vitals-publisher, as the ACL allows.
    bus = Bus("clinician-ui", mqtt_password("clinician-ui"), ("vitals-publisher", mqtt_password("vitals-publisher")))
    yield bus
    bus.close()
