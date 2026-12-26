"""Steps for features/whole_system.feature. Each scenario uses its own patient."""

import itertools
import time

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from harness import (
    CLOUD,
    HEALTHY,
    SEPSIS,
    SHOCK,
    Bedside,
    add_user,
    alarms_on_screen,
    compose,
    get,
    psql,
    start_postgres,
    ui_shows,
    ui_state,
    wait_for,
)

scenarios("features/whole_system.feature")

LOW_OXYGEN = "Oxygen level low"
STOPPED = {"hr": 0, "respiratory_rate": 0, "o2_sat": 0, "bp_sys": 0, "bp_dia": 0}
STOPPED_ALARMS = {
    "HR_LOW": "Heart rate low",
    "RR_LOW": "Breathing rate low",
    "SPO2_LOW": LOW_OXYGEN,
    "BP_SYS_LOW": "Blood pressure low",
}
_numbers = itertools.count(1)


@pytest.fixture
def patient():
    return f"bdd-{next(_numbers)}"


@pytest.fixture
def frozen_edge():
    """Freeze edge on call; it runs again after the scenario, whatever happened."""
    yield lambda: compose("pause", "edge")
    compose("unpause", "edge")
    wait_for("alarm monitoring to return", lambda: ui_state()["alarms"]["available"])


def cloud_events(patient):
    """The patient's alarm events in the cloud, oldest first."""
    events = get(f"{CLOUD}/api/v1/alarms/events?limit=100")
    return [e for e in reversed(events) if e["patient_id"] == patient]


@given("the whole system is running")
def whole_system(bus):
    compose("up", "-d", "broker", "cloud")
    assert bus.connected.wait(30)
    wait_for("edge", lambda: bus.status == "ok", 70)
    wait_for("the bedside screen", lambda: ui_state()["alarms"]["available"], 40)
    wait_for("the cloud", lambda: get(f"{CLOUD}/health")["status"] == "healthy", 60)


# ── The simulator ────────────────────────────────────────────────────────────
@when(parsers.parse("the simulator sends a {condition} patient"))
def simulator(condition, patient, request):
    """The shipped publisher is the only vitals writer in this scenario."""
    request.addfinalizer(lambda: compose("rm", "-sf", "publisher"))
    compose("up", "-d", "publisher", PUBLISHER_SCENARIO=condition, PUBLISHER_PATIENT=patient)


@then(parsers.parse("the bedside screen shows {level} risk and {alarm}"))
def screen_shows_risk(patient, level, alarm):
    def risk():
        state = ui_shows(patient)
        return state and state["prediction"]["available"] and state["prediction"]["level"]

    assert wait_for("the risk on screen", risk, 40) == level
    if alarm == "no alarm":
        assert alarms_on_screen(patient) == {}
    else:
        label = alarm.removeprefix("the alarm ")
        wait_for(label, lambda: label in alarms_on_screen(patient))


@then(parsers.parse("the cloud stores the same patient with {level} risk"))
def cloud_stores_risk(patient, level):
    levels = f"""SELECT DISTINCT p.risk_level FROM predictions p
        JOIN vitals v ON v.patient_id = p.patient_id AND v.timestamp = p.vitals_timestamp
        WHERE p.patient_id = '{patient}'"""
    assert wait_for("a stored reading with its risk", lambda: psql(levels)) == level


# ── Patient change ───────────────────────────────────────────────────────────
@given("the bedside screen shows a patient's risk")
def risk_on_screen(bus, patient):
    bus.score(patient)
    wait_for("the risk", lambda: ui_shows(patient)["prediction"]["available"])


@when("the next patient's vitals arrive before edge has scored them")
def next_patient(bus, patient, frozen_edge):
    frozen_edge()
    bus.send(f"{patient}-next", SHOCK)


@then("the bedside screen shows the new patient without a risk")
def new_patient_without_risk(patient):
    state = wait_for("the new patient", lambda: ui_shows(f"{patient}-next"))
    assert state["prediction"] == {"available": False, "reason": "Awaiting prediction for this patient"}


# ── Raising alarms ───────────────────────────────────────────────────────────
@given("a healthy patient")
def healthy_patient(bus, patient):
    bus.score(patient)


@when("one bad sample arrives between normal ones")
def one_bad_sample(bus, patient):
    bus.prediction_for(bus.send(patient, SHOCK))
    bus.score(patient)


@then("no alarm was raised")
def no_alarm(bus, patient):
    assert bus.events_of(patient) == []


@given("a patient who was healthy for 10 minutes")
def healthy_for_10_minutes(bus, patient):
    for _ in range(60):  # all the samples the model looks at
        vital = bus.send(patient, HEALTHY)
    bus.prediction_for(vital)


@when("the patient develops sepsis", target_fixture="samples_to_alarm")
def develops_sepsis(bus, patient):
    for count in range(1, 31):
        bus.prediction_for(bus.send(patient, SEPSIS))
        time.sleep(0.05)  # edge publishes the alarm right after the prediction
        if ("RAISED", "SEPSIS_RISK_HIGH") in bus.events_of(patient):
            return count
    pytest.fail("no sepsis risk alarm after 30 samples")


@then(parsers.parse("the sepsis risk alarm is raised within {limit:d} samples, 10 seconds apart"))
def raised_within(samples_to_alarm, limit):
    assert samples_to_alarm <= limit


# ── A stopped heart and a broken sensor ──────────────────────────────────────
@when("the patient's heart and breathing stop")
def heart_stops(bus, patient):
    # Two samples raise the alarms. After three of five, edge no longer scores the patient.
    for _ in range(3):
        bus.send(patient, **STOPPED)


@then("the bedside screen shows HIGH alarms for heart, breathing, oxygen and blood pressure")
def arrest_alarms(patient):
    expected = {(label, "HIGH", "ACTIVE_UNACKED") for label in STOPPED_ALARMS.values()}

    def shown():
        items = ui_state()["alarms"]["items"]
        return {(a["label"], a["priority"], a["state"]) for a in items if a["patient_id"] == patient}

    wait_for("the arrest alarms", lambda: shown() == expected, 5)


@then("the bedside screen shows a heart rate of 0 and no sepsis risk")
def zero_without_risk(patient):
    state = wait_for("no risk", lambda: (s := ui_shows(patient)) and not s["prediction"]["available"] and s, 5)
    assert (state["vitals"]["hr"], state["prediction"]["reason"]) == ("0", "Model degraded")


@then("the cloud history has the same alarms")
def arrest_in_cloud(patient):
    expected = {("RAISED", condition, "HIGH") for condition in STOPPED_ALARMS}
    wait_for(
        "the arrest in the cloud",
        lambda: {(e["event"], e["condition"], e["priority"]) for e in cloud_events(patient)} == expected,
    )


@when("the heart beats again")
def heart_beats(bus, patient):
    bus.score(patient)


@then("the bedside screen shows the sepsis risk again")
def risk_again(patient):
    wait_for("the risk", lambda: ui_shows(patient)["prediction"]["available"])


@when("the sensor sends impossible heart rates")
def broken_sensor(bus, patient, request):
    request.addfinalizer(lambda: bus.score(patient))  # ends the technical alarm
    for _ in range(3):
        bus.send(patient, hr=-1)


@then("the bedside screen shows a technical alarm and no patient alarm")
def technical_alarm_only(patient):
    def technical():
        return [a["label"] for a in ui_state()["alarms"]["items"] if a["technical"]]

    wait_for("the technical alarm", lambda: "Vitals cannot be read" in technical(), 5)
    assert alarms_on_screen(patient) == {}


# ── Keeping and ending alarms ────────────────────────────────────────────────
@given("a patient with a low oxygen alarm", target_fixture="alarm")
def low_oxygen_alarm(bus, patient):
    bus.score(patient)
    bus.send(patient, o2_sat=84.0)
    bus.send(patient, o2_sat=84.0)
    wait_for("the alarm on screen within 1 s", lambda: alarms_on_screen(patient), 1.0)
    assert alarms_on_screen(patient) == {LOW_OXYGEN: "ACTIVE_UNACKED"}
    return bus.alarms_of(patient)["SPO2_LOW"]


@given("a nurse has acknowledged the alarm")
def alarm_acknowledged(patient, alarm):
    acknowledge_signed_in(alarm)
    wait_for("the acknowledgement", lambda: alarms_on_screen(patient) == {LOW_OXYGEN: "ACTIVE_ACKED"})


@when("the oxygen level stays the same")
def oxygen_same(bus, patient):
    bus.score(patient, o2_sat=84.0)


@then("the alarm stays acknowledged")
def still_acknowledged(patient):
    assert alarms_on_screen(patient) == {LOW_OXYGEN: "ACTIVE_ACKED"}


@when("the oxygen level falls to 31%")
def oxygen_falls(bus, patient):
    for _ in range(2):
        bus.send(patient, o2_sat=31.0)


@then("the same alarm is unacknowledged again")
def alerts_again(bus, patient, alarm):
    wait_for("the alarm to alert again", lambda: alarms_on_screen(patient) == {LOW_OXYGEN: "ACTIVE_UNACKED"}, 5)
    assert bus.alarms_of(patient)["SPO2_LOW"]["alarm_id"] == alarm["alarm_id"]


@then("the cloud history shows that it was raised again")
def raised_again_in_cloud(patient):
    expected = ["RAISED", "ACKNOWLEDGED", "RAISED"]
    wait_for("the new event", lambda: [e["event"] for e in cloud_events(patient)] == expected)


@when("edge crashes and starts again")
def edge_crash(bus):
    before = bus.alarm_state["writer_session_id"]
    compose("kill", "-s", "KILL", "edge")
    compose("up", "-d", "edge")
    wait_for("the new edge", lambda: bus.alarm_state["writer_session_id"] != before)


@then("the bedside screen still shows the same alarm")
def same_alarm(bus, patient, alarm):
    assert bus.alarms_of(patient) == {"SPO2_LOW": alarm}
    assert wait_for("the alarm on screen", lambda: alarms_on_screen(patient)) == {LOW_OXYGEN: "ACTIVE_UNACKED"}


@given("the oxygen level is normal again")
def oxygen_normal(bus, patient):
    bus.score(patient)
    wait_for("the alarm to latch", lambda: alarms_on_screen(patient) == {LOW_OXYGEN: "LATCHED_UNACKED"})


@when("someone acknowledges the alarm without signing in", target_fixture="answer")
def acknowledge_signed_out(alarm):
    return Bedside().acknowledge(alarm)


@then("the request is refused and the alarm stays on screen")
def refused(answer, patient):
    assert answer == 401
    assert alarms_on_screen(patient) == {LOW_OXYGEN: "LATCHED_UNACKED"}


@when("a nurse signs in and acknowledges the alarm")
def acknowledge_signed_in(alarm):
    add_user("nurse-01", "271828")
    bedside = Bedside()
    assert bedside.post("/api/sign-in", user="nurse-01", pin="271828") == 200
    assert bedside.acknowledge(alarm) == 200


@then("the alarm leaves the screen")
def alarm_gone(patient):
    wait_for("the alarm to end", lambda: alarms_on_screen(patient) == {})


@then("the cloud history shows who acknowledged it")
def history_names_nurse(patient):
    events = wait_for("the end of the alarm", lambda: (e := cloud_events(patient)) and e[-1]["event"] == "ENDED" and e)
    assert [(e["event"], e["actor_id"]) for e in events] == [
        ("RAISED", None),
        ("CLEARED", None),
        ("ACKNOWLEDGED", "nurse-01"),
        ("ENDED", None),
    ]


# ── Failures ─────────────────────────────────────────────────────────────────
@given("the bedside screen confirms that alarms are monitored")
def monitored():
    assert ui_state()["alarms"]["available"]


@when("edge stops responding")
def edge_stops(frozen_edge):
    frozen_edge()


@then("the bedside screen says alarm monitoring is unavailable")
def monitoring_unavailable():
    wait_for("the warning", lambda: not ui_state()["alarms"]["available"], 20)


@given("the cloud database is down")
def database_down(request):
    request.addfinalizer(start_postgres)
    compose("stop", "-t", "5", "postgres")


@when("a patient's vitals become critical")
def critical(bus, patient):
    bus.score(patient, SHOCK)


@then("the bedside screen shows the alarms")
def alarms_shown(patient):
    wait_for("the alarms", lambda: alarms_on_screen(patient))


@then("the cloud history has every alarm event once the database is back")
def history_complete(bus, patient):
    start_postgres()
    wait_for("the cloud to catch up", lambda: get(f"{CLOUD}/health")["storage_backlog"] == 0, 60)

    def keys(events):
        return [(e["writer_session_id"], e["sequence"], e["event"]) for e in events if e["patient_id"] == patient]

    assert keys(cloud_events(patient)) == keys(bus.alarm_events)
