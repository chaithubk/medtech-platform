"""Steps for features/shipped_stack.feature, run by smoke.sh. Only reads from the stack."""

import json
import subprocess
import urllib.request

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from contract import contract_errors, fetch_all
from harness import (
    ALARM_STATE,
    PREDICTIONS,
    STATUS,
    UI,
    VITALS,
    Bus,
    get,
    latency_failures,
    ui_shows,
    ui_state,
    wait_for,
)

scenarios("features/shipped_stack.feature")

# The first score needs 5 readings, 10 s apart.
FIRST_RISK_S = 75


@pytest.fixture(scope="module")
def bus():
    """Listens to the shipped broker; unlike the shared fixture it starts no services."""
    # Here and not in a step, so that no schemas or no stack fails every scenario at once.
    fetch_all()
    bus = Bus()
    try:
        assert bus.connected.wait(60), "no MQTT broker on the published port"
        yield bus
    finally:
        bus.close()


def logs(container):
    result = subprocess.run(["docker", "logs", container], capture_output=True, text=True, check=True, timeout=30)
    return result.stdout + result.stderr


def payloads(bus, topic):
    return [json.loads(m.payload) for m in list(bus.messages) if m.topic == topic]


def live_risks(bus):
    """(prediction, arrival time) pairs, without a retained one: it arrives late by design."""
    return [
        (json.loads(m.payload), m.arrived_ms) for m in list(bus.messages) if m.topic == PREDICTIONS and not m.retained
    ]


@given("the shipped stack is running")
def shipped_stack(bus):
    wait_for("the bedside screen", lambda: get(f"{UI}/healthz"), 60)


# ── On screen ────────────────────────────────────────────────────────────────
@then("the bedside screen shows the simulated patient with a risk")
def patient_on_screen(bus):
    def shown():
        state = ui_shows(json.loads(bus.vitals[-1])["patient_id"]) if bus.vitals else None
        return state and state["status"] == "Connected" and state["prediction"]["available"]

    wait_for("the patient's risk on screen", shown, FIRST_RISK_S)


@then("the bedside screen confirms that there are no alarms")
def no_alarms(bus):
    alarms = wait_for("alarm monitoring", lambda: (a := ui_state()["alarms"])["available"] and a)
    assert alarms["items"] == []
    assert payloads(bus, ALARM_STATE)[-1]["alarms"] == []


@then("the dashboard page opens")
def page_opens():
    with urllib.request.urlopen(f"{UI}/", timeout=5) as resp:
        assert "MedTech Clinician Dashboard" in resp.read().decode()


# ── In time ──────────────────────────────────────────────────────────────────
@when(parsers.parse("edge scores {count:d} more readings"), target_fixture="risks")
def more_risks(bus, count):
    before = len(live_risks(bus))
    wait_for(f"{count} more risks", lambda: len(live_risks(bus)) >= before + count, FIRST_RISK_S + 10 * count)
    return live_risks(bus)[before:]


@then(parsers.parse("each risk arrives within {limit:d} ms of its vitals"))
def risk_in_time(risks, limit):
    assert latency_failures(risks, end_to_end_limit_ms=limit) == []


@then(parsers.parse("the model takes less than {limit:d} ms each time"))
def model_in_time(risks, limit):
    assert latency_failures(risks, inference_limit_ms=limit) == []


# ── By contract ──────────────────────────────────────────────────────────────
@when("vitals, risk, model status and alarm state have been sent")
def all_topics_sent(bus):
    for topic in (VITALS, PREDICTIONS, STATUS, ALARM_STATE):
        wait_for(topic, lambda: payloads(bus, topic), FIRST_RISK_S)


@then("every message follows its contract")
def follows_contract(bus):
    topics = (VITALS, PREDICTIONS, STATUS, ALARM_STATE)
    assert [error for t in topics for p in payloads(bus, t) for error in contract_errors(t, p)] == []


@then(parsers.parse("every heart rate is between {low:d} and {high:d}"))
def heart_rate(bus, low, high):
    assert [v["hr"] for v in payloads(bus, VITALS) if not low <= v["hr"] <= high] == []


@then("the model status is ok")
def model_ok(bus):
    assert payloads(bus, STATUS)[-1]["status"] == "ok"


@when(parsers.parse("{count:d} readings have been sent"))
def readings_sent(bus, count):
    wait_for(f"{count} readings", lambda: len(bus.vitals) >= count, 10 * count + 15)


@then("edge and the bedside screen have rejected no vitals")
def nothing_rejected():
    rejections = {
        "edge-analytics": ["Vital parsing error", "Vitals contract version incompatible"],
        "clinician-ui": ["Failed to parse vital payload", "Hard-failing vitals stream"],
    }
    found = [(name, line) for name, texts in rejections.items() for line in texts if line in logs(name)]
    assert found == []
    assert ui_state()["global_error"] == ""


@then("the bedside screen never called the vitals stale")
def never_stale():
    assert "Vital data is stale" not in logs("clinician-ui")
