"""Fault scenarios across edge, UI and cloud. The tests share one stack and run in order."""

import json
import time
from contextlib import contextmanager

import pytest
from websockets.sync.client import connect

from harness import (
    CLOUD,
    CLOUD_PORT,
    CLOUD_PREV,
    FILTER_SAMPLES,
    HEALTHY,
    SHOCK,
    Bedside,
    add_user,
    compose,
    get,
    psql,
    start_postgres,
    ui_state,
    wait_for,
)


def is_running(service):
    return bool(compose("ps", "-q", "--status", "running", service).strip())


def ui_shows(patient):
    state = ui_state()
    return state if state["vitals"] and state["vitals"]["patient_id"] == patient else None


# ── Late broker start ────────────────────────────────────────────────────────
def test_services_wait_for_a_late_broker(bus):
    assert wait_for("the UI", ui_state)["status"] == "Connecting..."
    time.sleep(10)
    # Neither has a restart policy, so a service that gave up would be gone.
    assert is_running("edge") and is_running("ui")

    compose("up", "-d", "broker")
    assert bus.connected.wait(30)
    wait_for("edge to report ok", lambda: bus.status == "ok", 70)
    wait_for("the UI to connect", lambda: ui_state()["status"] in ("Connected", "No Data"), 40)

    bus.score("late-broker")
    wait_for("the risk on screen", lambda: ui_shows("late-broker")["prediction"]["available"])


def test_services_recover_from_a_broker_restart(bus):
    bus.status = None
    compose("restart", "-t", "2", "broker")
    wait_for("edge to republish its status", lambda: bus.status == "ok", 40)
    wait_for("the UI to reconnect", lambda: ui_state()["status"] != "Connecting...", 40)
    bus.score("broker-restart")
    wait_for("vitals on screen", lambda: ui_shows("broker-restart"))


# ── Two patients ─────────────────────────────────────────────────────────────
def test_scores_do_not_mix_patients(bus):
    alone = bus.score("patient-a", HEALTHY)["risk_score"]
    for i in range(5):
        shock = bus.score("patient-b", SHOCK, hr=134.0 + i)["risk_score"]
    after_b = bus.score("patient-a", HEALTHY)["risk_score"]
    # A window that still held patient B's samples would score A as septic.
    assert shock - alone > 50
    assert after_b == pytest.approx(alone)


def test_ui_never_shows_another_patients_risk(bus):
    bus.score("patient-a")
    wait_for("patient A's risk", lambda: ui_shows("patient-a")["prediction"]["available"])
    compose("pause", "edge")
    try:
        bus.send("patient-b", SHOCK)
        state = wait_for("patient B's vitals", lambda: ui_shows("patient-b"))
        assert state["prediction"] == {"available": False, "reason": "Awaiting prediction for this patient"}
    finally:
        compose("unpause", "edge")
    bus.score("patient-b", SHOCK)
    wait_for("patient B's own risk", lambda: ui_shows("patient-b")["prediction"]["available"])


# ── Alarms ───────────────────────────────────────────────────────────────────
# These run before the stale-feed test, which moves the sample clock ahead of edge's.
def alarms_on_screen(patient):
    alarms = ui_state()["alarms"]
    shown = {a["label"]: a["state"] for a in alarms["items"] if a["patient_id"] == patient}
    return shown if alarms["available"] else None


def test_one_bad_sample_raises_no_alarm(bus):
    bus.score("alarm-spike")
    spike = bus.send("alarm-spike", SHOCK)
    assert bus.prediction_for(spike)["risk_level"] == "LOW"
    bus.score("alarm-spike")
    assert bus.events_of("alarm-spike") == []


def test_an_alarm_is_shown_survives_an_edge_crash_and_ends_when_acknowledged(bus):
    patient = "alarm-spo2"
    bus.score(patient)
    bus.send(patient, o2_sat=84.0)
    bus.send(patient, o2_sat=84.0)
    wait_for("the alarm on screen within 1 s", lambda: alarms_on_screen(patient), 1.0)
    assert alarms_on_screen(patient) == {"Oxygen level low": "ACTIVE_UNACKED"}
    raised = bus.alarms_of(patient)["SPO2_LOW"]

    before = bus.alarm_state["writer_session_id"]
    compose("kill", "-s", "KILL", "edge")
    compose("up", "-d", "edge")
    wait_for("the new edge to publish alarms", lambda: bus.alarm_state["writer_session_id"] != before)
    assert bus.alarms_of(patient) == {"SPO2_LOW": raised}

    # The cause is gone, but nobody has seen the alarm yet.
    bus.score(patient)
    wait_for("the alarm to latch", lambda: alarms_on_screen(patient) == {"Oxygen level low": "LATCHED_UNACKED"})
    add_user("nurse-01", "271828")
    bedside = Bedside()
    assert bedside.acknowledge(raised) == 401, "acknowledged without signing in"
    assert bedside.post("/api/sign-in", user="nurse-01", pin="000000") == 403
    assert bedside.post("/api/sign-in", user="nurse-01", pin="271828") == 200
    assert bedside.acknowledge(raised) == 200
    wait_for("the alarm to end", lambda: alarms_on_screen(patient) == {})
    assert [event for event, _ in bus.events_of(patient)] == ["RAISED", "CLEARED", "ACKNOWLEDGED", "ENDED"]
    (acknowledged,) = [e for e in bus.alarm_events if e["event"] == "ACKNOWLEDGED" and e["patient_id"] == patient]
    assert acknowledged["actor_id"] == "nurse-01"


def test_a_silent_edge_is_never_shown_as_no_alarms(bus):
    bus.score("alarm-silent")
    wait_for("live alarm monitoring", lambda: ui_state()["alarms"]["available"])
    compose("pause", "edge")
    try:
        wait_for("alarm monitoring to be unavailable", lambda: not ui_state()["alarms"]["available"], 20)
    finally:
        compose("unpause", "edge")
    wait_for("alarm monitoring to return", lambda: ui_state()["alarms"]["available"])


# ── Risk from the real publisher ─────────────────────────────────────────────
@contextmanager
def real_publisher(scenario, patient):
    """The shipped publisher is the only vitals writer inside this block."""
    compose("up", "-d", "publisher", PUBLISHER_SCENARIO=scenario, PUBLISHER_PATIENT=patient)
    try:
        yield
    finally:
        compose("rm", "-sf", "publisher")


@pytest.mark.parametrize(
    "scenario, stage, level, low, high",
    [("healthy", "none", "LOW", 0, 30), ("critical", "septic_shock", "HIGH", 70, 100)],
)
def test_publisher_scenario_reaches_the_screen(bus, scenario, stage, level, low, high):
    patient = f"publisher-{scenario}"
    with real_publisher(scenario, patient):
        first = FILTER_SAMPLES - 1  # the first sample that is scored
        wait_for("three scored samples", lambda: bus.vitals_of(patient)[first + 2 :], 40)
        vitals = bus.vitals_of(patient)[first : first + 3]
        for vital in vitals:
            assert (vital["scenario"], vital["sepsis_stage"]) == (scenario, stage)
            prediction = bus.prediction_for(vital)
            assert prediction["risk_level"] == level, prediction
            assert low <= prediction["risk_score"] <= high, prediction

        state = wait_for("the risk on screen", lambda: (s := ui_shows(patient)) and s["prediction"]["available"] and s)
        assert state["status"] == "Connected"
        assert state["prediction"]["level"] == level, state["prediction"]
        assert low <= int(state["prediction"]["risk"]) <= high
        if level == "HIGH":
            assert "Sepsis risk high" in wait_for("the alarms on screen", lambda: alarms_on_screen(patient))
        else:
            assert alarms_on_screen(patient) == {}


# ── Bad message ──────────────────────────────────────────────────────────────
def test_a_bad_message_is_dropped_and_the_next_one_counts(bus):
    bus.score("bad-message", hr=81.0)
    wait_for("the good sample", lambda: ui_shows("bad-message"))
    missing = bus.vital("bad-message", hr=82.0)
    del missing["bp_sys"]
    rejected = [
        "{not json",
        json.dumps(missing),
        json.dumps(bus.vital("bad-message", hr=900.0)),
        json.dumps(bus.vital("bad-message", hr=83.0, version="99.0.0")),
    ]
    before = len(bus.predictions)
    for payload in rejected:
        bus.send_raw(payload)
        time.sleep(0.5)
        state = ui_state()
        assert (state["status"], state["vitals"]["hr"]) == ("Connected", "81"), payload[:60]
    assert len(bus.predictions) == before, "edge scored a rejected sample"

    bus.score("bad-message", hr=84.0)
    state = wait_for("the next good sample", lambda: (s := ui_state())["vitals"]["hr"] == "84" and s)
    assert (state["status"], state["global_error"]) == ("Connected", "")


# ── Stale feed ───────────────────────────────────────────────────────────────
def test_a_silent_feed_turns_stale_and_recovers(bus):
    fresh = bus.score("stale-feed", HEALTHY)["risk_score"]
    for _ in range(5):
        shock = bus.score("stale-feed", SHOCK)["risk_score"]
    assert shock - fresh > 50
    state = wait_for("the UI to mark the feed stale", lambda: (s := ui_state())["status"] == "Stale Data" and s)
    assert state["prediction"]["available"] is False
    assert state["age_s"] >= 5

    # Two minutes later: edge must not bridge the gap with the old samples.
    bus._last_ts += 120_000
    assert bus.score("stale-feed", HEALTHY)["risk_score"] == pytest.approx(fresh)
    wait_for("the UI to recover", lambda: ui_state()["status"] == "Connected")


def test_a_crashed_edge_is_reported_and_its_risk_withdrawn(bus):
    bus.score("edge-crash")
    compose("kill", "-s", "KILL", "edge")
    wait_for("the last will", lambda: bus.status == "degraded")
    state = wait_for("the UI to withdraw the risk", lambda: not (s := ui_state())["prediction"]["available"] and s)
    assert state["prediction"]["reason"] == "Model degraded"
    compose("up", "-d", "edge")
    wait_for("edge to recover", lambda: bus.status == "ok")


# ── Postgres upgrade ─────────────────────────────────────────────────────────
def test_the_new_api_upgrades_the_previous_database(bus):
    # The previous API gave up on the late broker, so give it a fresh start.
    compose("restart", "-t", "2", "cloud-prev")
    wait_for("the previous API", lambda: get(f"{CLOUD_PREV}/health"), 60)

    def stored():
        bus.send("before-upgrade", SHOCK)
        return int(psql("SELECT count(*) FROM vitals")) >= FILTER_SAMPLES + 2

    wait_for("readings from the previous API", stored, 60)
    compose("rm", "-sf", "cloud-prev")
    time.sleep(1)
    counts = "SELECT (SELECT count(*) FROM vitals), (SELECT count(*) FROM predictions), (SELECT count(*) FROM alerts)"
    before = psql(counts)
    assert "0" not in before.split("|"), f"nothing to upgrade: {before}"
    assert psql("SELECT to_regclass('uq_vitals_patient_timestamp') IS NULL") == "t"
    compose("exec", "-T", "postgres", "sh", "-c", "pg_dump -U medtech -Fc telemetry > /tmp/before.dump")

    compose("up", "-d", "cloud")
    wait_for("the upgrade", lambda: psql("SELECT to_regclass('uq_predictions_patient_timestamp')"), 60)
    wait_for("a healthy API", lambda: get(f"{CLOUD}/health")["status"] == "healthy")
    assert psql(counts) == before

    # The documented way back is the backup, so it has to restore.
    psql("CREATE DATABASE restored")
    compose("exec", "-T", "postgres", "pg_restore", "-U", "medtech", "-d", "restored", "/tmp/before.dump")
    assert psql(counts, "restored") == before


def test_two_patients_in_the_same_millisecond_are_both_stored(bus):
    first = bus.send("same-ms-a")
    bus.send("same-ms-b", timestamp=first["timestamp"])
    query = f"SELECT string_agg(patient_id, ',' ORDER BY patient_id) FROM vitals WHERE timestamp = {first['timestamp']}"
    wait_for("both readings", lambda: psql(query) == "same-ms-a,same-ms-b")


# ── Database failure ─────────────────────────────────────────────────────────
def test_alarm_history_survives_a_database_outage(bus):
    patient = "db-outage"
    # The stale feed test left the sample clock ahead, and edge raises no alarm for such a sample.
    bus._last_ts = 0
    # No queue limit: websockets 14.1 never returns from close() with more than 16 unread messages.
    with connect(f"ws://127.0.0.1:{CLOUD_PORT}/api/v1/stream", max_queue=None) as ws:
        compose("stop", "-t", "5", "postgres")
        bus.score(patient, SHOCK)
        wait_for("the alarm at the bedside", lambda: alarms_on_screen(patient))

        live = None
        deadline = time.monotonic() + 15
        while live is None and time.monotonic() < deadline:
            message = json.loads(ws.recv(timeout=15))
            if message["type"] == "alarm_event" and message["data"]["patient_id"] == patient:
                live = message["data"]
        assert live, "no live alarm event while the database was down"

    health = wait_for("degraded health", lambda: (h := get(f"{CLOUD}/health"))["status"] == "degraded" and h)
    assert (health["mqtt"], health["database"]) == ("connected", "unavailable")
    assert health["storage_backlog"] >= 1

    start_postgres()
    wait_for("the backlog to drain", lambda: get(f"{CLOUD}/health")["storage_backlog"] == 0, 60)
    history = get(f"{CLOUD}/api/v1/alarms/events?limit=100")[::-1]
    stored = [(e["writer_session_id"], e["sequence"], e["event"]) for e in history if e["patient_id"] == patient]
    sent = [(e["writer_session_id"], e["sequence"], e["event"]) for e in bus.alarm_events if e["patient_id"] == patient]
    assert stored == sent, "the history differs from what edge reported"
