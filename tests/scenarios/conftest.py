import pytest

from harness import Bus, compose, start_postgres


def pytest_configure(config):
    config.addinivalue_line("markers", "smoke: runs on the shipped docker-compose.yml, see smoke.sh")


@pytest.fixture(scope="session")
def stack():
    """Edge, UI and the previous cloud API are up; the broker is not."""
    start_postgres()
    compose("up", "-d", "edge", "ui", "cloud-prev")


@pytest.fixture(scope="session")
def bus(stack):
    bus = Bus()
    yield bus
    bus.close()
