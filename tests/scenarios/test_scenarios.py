"""Start-up, recovery and upgrade faults. The tests share one stack and run in order:
the broker is down at first and the previous cloud API is still running.

What users see is in features/whole_system.feature, which runs afterwards.
"""

import json
import time

import pytest

from harness import (
    CLOUD,
    CLOUD_PREV,
    FILTER_SAMPLES,
    HEALTHY,
    SHOCK,
    compose,
    get,
    psql,
    ui_shows,
    ui_state,
    wait_for,
)


def is_running(service):
    return bool(compose("ps", "-q", "--status", "running", service).strip())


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
    bus._last_ts = 0  # back to the real time: edge raises no alarm for a sample from the future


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
    # A fresh start, so the previous API subscribes through a bridge that is already connected.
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
