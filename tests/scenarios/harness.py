"""Stack control and MQTT/HTTP access for the scenarios."""

import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple

import paho.mqtt.client as mqtt

from contract import VERSION

COMPOSE_FILE = Path(__file__).with_name("docker-compose.yml")
MQTT_PORT = int(os.environ.get("SCENARIO_MQTT_PORT", 21883))
UI = f"http://127.0.0.1:{os.environ.get('SCENARIO_UI_PORT', 28080)}"
CLOUD_PORT = os.environ.get("SCENARIO_CLOUD_PORT", 28000)
CLOUD = f"http://127.0.0.1:{CLOUD_PORT}"
CLOUD_PREV = f"http://127.0.0.1:{os.environ.get('SCENARIO_CLOUD_PREV_PORT', 28001)}"

VITALS = "medtech/vitals/latest"
PREDICTIONS = "medtech/predictions/sepsis"
STATUS = "medtech/predictions/status"
ALARM_STATE = "medtech/alarms/state"
ALARM_EVENTS = "medtech/alarms/events"

# Edge scores the median of this many samples, so a new patient has no score before.
FILTER_SAMPLES = 5

HEALTHY = {
    "hr": 78.0, "bp_sys": 121.0, "bp_dia": 79.0, "o2_sat": 98.0, "temperature": 36.9,
    "respiratory_rate": 15.0, "wbc": 7.2, "lactate": 0.9, "creatinine": 0.9,
    "altered_mentation": False, "sirs_score": 0, "qsofa_score": 0, "sepsis_stage": "none",
    "scenario": "healthy", "scenario_stage": "healthy", "quality": "good",
}  # fmt: skip
SHOCK = {
    "hr": 138.0, "bp_sys": 82.0, "bp_dia": 44.0, "o2_sat": 84.0, "temperature": 39.8,
    "respiratory_rate": 32.0, "wbc": 18.0, "lactate": 5.1, "creatinine": 3.4,
    "altered_mentation": True, "sirs_score": 4, "qsofa_score": 3, "sepsis_stage": "septic_shock",
    "scenario": "critical", "scenario_stage": "septic_shock", "quality": "good",
}  # fmt: skip

# Early sepsis: closer to the limits than SHOCK, so the score climbs more slowly.
SEPSIS = {
    "hr": 125.0, "bp_sys": 95.0, "bp_dia": 55.0, "o2_sat": 88.0, "temperature": 39.5,
    "respiratory_rate": 26.0, "wbc": 14.5, "lactate": 3.2, "creatinine": 2.2,
    "altered_mentation": True, "sirs_score": 3, "qsofa_score": 2, "sepsis_stage": "sepsis",
    "scenario": "sepsis", "scenario_stage": "sepsis_onset", "quality": "good",
}  # fmt: skip


def compose(*args, check=True, stdin=None, **env):
    result = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), *args],
        capture_output=True,
        input=stdin,
        text=True,
        env={**os.environ, **env},
    )
    if check and result.returncode:
        raise RuntimeError(f"docker compose {' '.join(args)}: {result.stderr}")
    return result.stdout


def psql(sql, database="telemetry"):
    # Over TCP: the socket also answers while the image is still running init.sql.
    return compose(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-h",
        "127.0.0.1",
        "-U",
        "medtech",
        "-d",
        database,
        "-v",
        "ON_ERROR_STOP=1",
        "-Atc",
        sql,
    ).strip()


def start_postgres():
    compose("up", "-d", "postgres")
    wait_for("Postgres", lambda: psql("SELECT 1"), 60)


def latency_failures(samples, end_to_end_limit_ms=None, inference_limit_ms=None):
    """Why (prediction, arrival time in epoch ms) samples miss a limit; no samples is a failure too."""
    failures = [] if samples else ["no predictions"]
    for prediction, arrived_ms in samples:
        for what, took_ms, limit_ms in (
            ("vitals to prediction", arrived_ms - prediction["vitals_timestamp"], end_to_end_limit_ms),
            ("inference", prediction["model_latency_ms"], inference_limit_ms),
        ):
            # A negative delay means the clocks disagree, so the measurement proves nothing.
            if limit_ms is not None and not 0 <= took_ms < limit_ms:
                failures.append(f"{what} took {took_ms:.1f} ms, limit {limit_ms} ms")
    return failures


def get(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read())


def ui_state():
    return get(f"{UI}/api/state")


def ui_shows(patient):
    """The screen state if it shows this patient's vitals, else None."""
    state = ui_state()
    return state if state["vitals"] and state["vitals"]["patient_id"] == patient else None


def alarms_on_screen(patient):
    """The patient's alarms by label, or None while alarm monitoring is unavailable."""
    alarms = ui_state()["alarms"]
    shown = {a["label"]: a["state"] for a in alarms["items"] if a["patient_id"] == patient}
    return shown if alarms["available"] else None


class Bedside:
    """A browser at the bedside: calls the UI like its page does and keeps the session cookie."""

    def __init__(self):
        self._open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor()).open

    def post(self, path, **body):
        """Return the HTTP status."""
        request = urllib.request.Request(f"{UI}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with self._open(request, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            return exc.code

    def acknowledge(self, alarm):
        return self.post("/api/acknowledge", alarm_id=alarm["alarm_id"], patient_id=alarm["patient_id"])


def add_user(user, pin):
    compose("exec", "-T", "ui", "python3", "-m", "clinician_ui.auth", user, "/tmp/users.json", stdin=f"{pin}\n{pin}\n")


def wait_for(what, probe, timeout=30.0):
    """Poll ``probe`` until it returns something truthy; fail with its last result."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = probe()
            if last:
                return last
        except (OSError, ValueError, RuntimeError) as exc:
            last = exc
        time.sleep(0.25)
    raise AssertionError(f"timed out after {timeout:.0f} s waiting for {what}; last: {last!r}")


class Message(NamedTuple):
    topic: str
    payload: bytes
    arrived_ms: float
    retained: bool


def mqtt_password(user):
    """The password the scenario stack provisioned for a broker account."""
    path = f"/var/lib/medtech/mqtt/{user}.pw"
    return compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "cat", "broker-provision", path).strip()


class Bus:
    """The vitals writer unless the real publisher runs, and a record of the bus."""

    def __init__(self, username, password, writer=None):
        """Read as one broker account. ``writer`` is the (account, password) that sends vitals."""
        self.version = VERSION
        self.messages = []
        self.vitals = []
        self.predictions = []
        self.status = None
        self.alarm_state = None
        self.alarm_events = []
        self.connected = threading.Event()
        self._last_ts = 0
        self._lock = threading.Lock()
        self._up = {}
        self._client = self._start(username, password, self._on_connect)
        self._client.on_message = self._on_message
        self._writer = self._client if writer is None else self._start(*writer)

    def _start(self, username, password, subscribe=None):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self._up[client] = False

        def on_connect(client, _userdata, _flags, reason_code, _properties):
            if reason_code.is_failure:
                return
            if subscribe:
                subscribe(client)
            self._mark(client, True)

        client.on_connect = on_connect
        client.on_disconnect = lambda client, *_: self._mark(client, False)
        client.reconnect_delay_set(1, 2)
        client.username_pw_set(username, password)
        client.connect_async("127.0.0.1", MQTT_PORT)
        client.loop_start()
        return client

    def _mark(self, client, up):
        """``connected`` is set while every client of the bus is connected."""
        with self._lock:
            self._up[client] = up
            if all(self._up.values()):
                self.connected.set()
            else:
                self.connected.clear()

    @staticmethod
    def _on_connect(client):
        client.subscribe([(VITALS, 1), (PREDICTIONS, 1), (STATUS, 1), (ALARM_STATE, 1), (ALARM_EVENTS, 1)])

    def _on_message(self, _client, _userdata, msg):
        self.messages.append(Message(msg.topic, msg.payload, time.time() * 1000, msg.retain))
        if msg.topic == VITALS:
            self.vitals.append(msg.payload)  # raw: some tests send invalid JSON
            return
        payload = json.loads(msg.payload)
        if msg.topic == STATUS:
            self.status = payload["status"]
        elif msg.topic == ALARM_STATE:
            self.alarm_state = payload
        elif msg.topic == ALARM_EVENTS:
            self.alarm_events.append(payload)
        else:
            self.predictions.append(payload)

    def close(self):
        for client in {self._client, self._writer}:
            client.disconnect()
            client.loop_stop()

    def vital(self, patient, base=HEALTHY, **overrides):
        """A contract-valid sample, 200 ms after the previous one unless given a timestamp."""
        self._last_ts = max(int(time.time() * 1000), self._last_ts + 200)
        return {
            "version": self.version,
            "timestamp": self._last_ts,
            "patient_id": patient,
            "sepsis_onset_ts": None,
            "source": "simulator",
            **base,
            **overrides,
        }

    def send_raw(self, payload):
        info = self._writer.publish(VITALS, payload, qos=1)
        info.wait_for_publish(5)
        assert info.is_published(), "broker did not acknowledge the sample"

    def send(self, patient, base=HEALTHY, **overrides):
        vital = self.vital(patient, base, **overrides)
        self.send_raw(json.dumps(vital))
        return vital

    def alarms_of(self, patient):
        """Current alarms of one patient, by condition."""
        state = self.alarm_state or {"alarms": []}
        return {a["condition"]: a for a in state["alarms"] if a["patient_id"] == patient}

    def events_of(self, patient):
        return [(e["event"], e["condition"]) for e in self.alarm_events if e["patient_id"] == patient]

    def prediction_for(self, vital, timeout=15.0):
        def find():
            return next(
                (
                    p
                    for p in self.predictions
                    if (p["patient_id"], p["vitals_timestamp"]) == (vital["patient_id"], vital["timestamp"])
                ),
                None,
            )

        return wait_for(f"a prediction for {vital['patient_id']} at {vital['timestamp']}", find, timeout)

    def vitals_of(self, patient):
        """Samples of one patient, for tests where the real publisher is the writer."""
        samples = []
        for raw in list(self.vitals):
            try:
                samples.append(json.loads(raw))
            except ValueError:
                continue
        return [s for s in samples if s["patient_id"] == patient]

    def score(self, patient, base=HEALTHY, **overrides):
        """Send enough equal samples to fill edge's median filter; return the last one's score."""
        for _ in range(FILTER_SAMPLES):
            vital = self.send(patient, base, **overrides)
        return self.prediction_for(vital)
