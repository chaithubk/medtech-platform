"""Integration tests for MedTech platform."""

import json
import os
import subprocess
import time
import sys
import re
import urllib.request
from typing import Optional

try:
    import jsonschema
except ImportError:  # pragma: no cover - reported by the contract tests
    jsonschema = None

CONTRACT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "contracts", "predictions")

# docs/prd/PRD-005-platform.md (vitals to prediction) and edge-analytics PRD-003 (inference).
MAX_END_TO_END_MS = 500
MAX_INFERENCE_MS = 100
LATENCY_SAMPLES = 3

MQTT_CLIENT_IMAGE = "eclipse-mosquitto:2"
# 2.5 x PUBLISH_INTERVAL_S (10 s), so one missed reading does not fail a check.
VITALS_WAIT_S = 25


class MQTTTester:
    """Test MQTT communication between services."""

    @staticmethod
    def ensure_client_image() -> None:
        """Pull the client image up front, so no check's timeout has to cover the download."""
        if subprocess.run(["docker", "image", "inspect", MQTT_CLIENT_IMAGE], capture_output=True).returncode == 0:
            return
        subprocess.run(["docker", "pull", "--quiet", MQTT_CLIENT_IMAGE], check=True, timeout=180)

    @staticmethod
    def subscribe_topic(topic: str, timeout_sec: int = 5) -> Optional[str]:
        """Subscribe to MQTT topic and get first message."""
        try:
            cmd = [
                "docker", "run", "--rm",
                "--network", "medtech-platform_medtech-network",
                "--entrypoint", "mosquitto_sub",
                MQTT_CLIENT_IMAGE,
                "-h", "vitals-publisher",
                "-p", "1883",
                "-t", topic,
                "-C", "1",
                "-W", str(timeout_sec),
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec+5)
            if not result.stdout:
                return None

            output = result.stdout.strip()

            # Handle both single-line and pretty-printed multi-line JSON output.
            start_idx = output.find("{")
            end_idx = output.rfind("}")
            if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                return output[start_idx:end_idx + 1]

            return None
        except Exception as e:
            print(f"❌ Error subscribing to {topic}: {e}")
            return None

    @staticmethod
    def timed_messages(topic: str, count: int, timeout_sec: int) -> list:
        """Return up to ``count`` (JSON payload, arrival time in epoch ms) pairs."""
        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "--network", "medtech-platform_medtech-network",
                "--entrypoint", "mosquitto_sub",
                MQTT_CLIENT_IMAGE,
                "-h", "vitals-publisher",
                "-t", topic,
                "-C", str(count),
                "-W", str(timeout_sec),
                "-F", "%U %x",  # arrival time in seconds, payload in hex
            ],
            capture_output=True,
            text=True,
            timeout=timeout_sec + 15,
        )
        pairs = (line.split() for line in result.stdout.splitlines())
        return [(json.loads(bytes.fromhex(payload)), float(at) * 1000) for at, payload in pairs]

    @staticmethod
    def validate_json(data: str) -> bool:
        """Validate JSON format."""
        try:
            json.loads(data)
            return True
        except json.JSONDecodeError:
            return False


class ContainerLogTester:
    """Helpers for asserting service logs during integration smoke checks."""

    @staticmethod
    def get_logs(container: str) -> str:
        """Fetch current logs for a docker container."""
        try:
            result = subprocess.run(
                ["docker", "logs", container],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return (result.stdout or "") + (result.stderr or "")
        except Exception as e:
            print(f"❌ Error reading logs for {container}: {e}")
            return ""

    @staticmethod
    def wait_for_log(container: str, pattern: str, timeout_sec: int = 30) -> bool:
        """Poll logs until a regex pattern appears or timeout expires."""
        end_time = time.time() + timeout_sec
        while time.time() < end_time:
            logs = ContainerLogTester.get_logs(container)
            if re.search(pattern, logs):
                return True
            time.sleep(2)
        return False
    
def test_vitals_flow():
    """Test vitals publisher → MQTT flow."""
    print("📊 Test 1: Vitals Flow")
    print("-" * 50)
    
    # Wait for vitals to be published
    time.sleep(10)
    
    vital_data = MQTTTester.subscribe_topic("medtech/vitals/latest", timeout_sec=VITALS_WAIT_S)
    
    if not vital_data:
        print("❌ FAILED: No vital data received")
        return False
    
    if not MQTTTester.validate_json(vital_data):
        print(f"❌ FAILED: Invalid JSON: {vital_data}")
        return False
    
    vital = json.loads(vital_data)
    
    # Validate vital structure
    required_fields = ["timestamp", "hr", "bp_sys", "bp_dia", "o2_sat", "temperature"]
    for field in required_fields:
        if field not in vital:
            print(f"❌ FAILED: Missing field '{field}'")
            return False
    
    # Validate vital ranges
    if not (30 <= vital["hr"] <= 200):
        print(f"❌ FAILED: HR out of range: {vital['hr']}")
        return False
    
    print("✅ PASSED: Vitals flow working")
    print(f"   Received: {vital}")
    return True


def test_analytics_flow():
    """Test analytics → MQTT predictions flow."""
    print("\n🧠 Test 2: Analytics Flow")
    print("-" * 50)
    
    # Edge scores the median of the last 5 samples, so the first prediction can take 50 s.
    prediction_data = MQTTTester.subscribe_topic("medtech/predictions/sepsis", timeout_sec=75)
    
    if not prediction_data:
        print("❌ FAILED: No prediction data received")
        return False
    
    if not MQTTTester.validate_json(prediction_data):
        print(f"❌ FAILED: Invalid JSON: {prediction_data}")
        return False
    
    prediction = json.loads(prediction_data)
    errors = contract_errors(prediction, "predictions.schema.json")
    if errors:
        print(f"❌ FAILED: prediction violates contract: {errors}")
        return False

    print("✅ PASSED: Analytics flow working")
    print(f"   Received: {prediction}")
    return True


def contract_errors(payload: dict, schema_file: str) -> list:
    """Return contract violations for payload, pinned in contracts/predictions/contract-pin.json."""
    if jsonschema is None:
        return ["jsonschema not installed (pip install -r tests/requirements.txt)"]
    with open(os.path.join(CONTRACT_DIR, schema_file), encoding="utf-8") as fh:
        schema = json.load(fh)
    validator = jsonschema.Draft7Validator(schema)
    return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in validator.iter_errors(payload)]


def test_prediction_status():
    """Retained model status on medtech/predictions/status must be contract-valid and ok."""
    print("\n🩺 Test 2b: Prediction Status")
    print("-" * 50)

    status_data = MQTTTester.subscribe_topic("medtech/predictions/status", timeout_sec=10)
    if not status_data:
        print("❌ FAILED: No retained status on medtech/predictions/status")
        return False

    status = json.loads(status_data)
    errors = contract_errors(status, "prediction-status.schema.json")
    if errors:
        print(f"❌ FAILED: status violates contract: {errors}")
        return False
    if status["status"] != "ok":
        print(f"❌ FAILED: model status is {status['status']}")
        return False

    print(f"✅ PASSED: Prediction status {status['status']}")
    return True


def test_alarm_state():
    """Healthy vitals raise no alarm, and the dashboard says that alarms are monitored."""
    print("\n🔔 Test 2c: Alarm State")
    print("-" * 50)

    data = MQTTTester.subscribe_topic("medtech/alarms/state", timeout_sec=10)
    if not data:
        print("❌ FAILED: No alarm state on medtech/alarms/state")
        return False
    state = json.loads(data)
    errors = contract_errors(state, os.path.join("..", "alarms", "alarm-state.schema.json"))
    if errors:
        print(f"❌ FAILED: alarm state violates contract: {errors}")
        return False
    if state["alarms"]:
        print(f"❌ FAILED: alarms on healthy vitals: {[a['condition'] for a in state['alarms']]}")
        return False

    url = os.environ.get("CLINICIAN_UI_URL", "http://localhost:8080")
    with urllib.request.urlopen(f"{url}/api/state", timeout=5) as resp:  # nosec B310
        shown = json.loads(resp.read())["alarms"]
    if not shown["available"] or shown["items"]:
        print(f"❌ FAILED: dashboard does not show 'no alarms': {shown}")
        return False

    print("✅ PASSED: No alarms, and the dashboard is monitoring")
    return True


def test_end_to_end():
    """Test complete end-to-end flow."""
    print("\n🔄 Test 3: End-to-End Flow")
    print("-" * 50)
    
    # Collect metrics over time
    vitals_count = 0
    predictions_count = 0
    
    print("Monitoring MQTT traffic for 30 seconds...")
    
    for i in range(3):
        vital_data = MQTTTester.subscribe_topic("medtech/vitals/latest", timeout_sec=12)
        if vital_data and MQTTTester.validate_json(vital_data):
            vitals_count += 1
            print(f"  ✅ Vital #{vitals_count} received")
        
        time.sleep(5)
        
        prediction_data = MQTTTester.subscribe_topic("medtech/predictions/sepsis", timeout_sec=5)
        if prediction_data and MQTTTester.validate_json(prediction_data):
            predictions_count += 1
            print(f"  ✅ Prediction #{predictions_count} received")
    
    if vitals_count >= 2 and predictions_count >= 1:
        print("✅ PASSED: End-to-end flow working")
        print(f"   Vitals: {vitals_count}, Predictions: {predictions_count}")
        return True
    else:
        print(f"❌ FAILED: Not enough data (Vitals: {vitals_count}, Predictions: {predictions_count})")
        return False


def latency_failures(samples: list) -> list:
    """Return why the samples miss the PRD-005 limits; no samples is a failure too.

    Each sample is (prediction payload, arrival time at a subscriber in epoch ms).
    """
    failures = []
    if len(samples) < LATENCY_SAMPLES:
        failures.append(f"received {len(samples)} predictions, need {LATENCY_SAMPLES}")
    for prediction, arrived_ms in samples:
        inference_ms = prediction["model_latency_ms"]
        end_to_end_ms = arrived_ms - prediction["vitals_timestamp"]
        print(f"  inference {inference_ms:.1f} ms, vitals to prediction {end_to_end_ms:.0f} ms")
        if not 0 <= inference_ms < MAX_INFERENCE_MS:
            failures.append(f"inference took {inference_ms:.1f} ms, limit {MAX_INFERENCE_MS} ms")
        # A negative delay means the clocks disagree, so the measurement proves nothing.
        if not 0 <= end_to_end_ms < MAX_END_TO_END_MS:
            failures.append(f"vitals to prediction took {end_to_end_ms:.0f} ms, limit {MAX_END_TO_END_MS} ms")
    return failures


def test_latency():
    """Predictions must follow their vitals within the latency limits."""
    print("\n⚡ Test 4: Latency Check")
    print("-" * 50)

    failures = latency_failures(MQTTTester.timed_messages("medtech/predictions/sepsis", LATENCY_SAMPLES, 60))
    if failures:
        print(f"❌ FAILED: {'; '.join(failures)}")
        return False

    print("✅ PASSED: Latency within limits")
    return True


def test_clinician_ui_flow():
    """Test clinician-ui receives MQTT, updates its model and serves it over HTTP."""
    print("\n🖥️ Test 5: Clinician UI MQTT → UIModel Flow")
    print("-" * 50)

    # Wait for expected end-to-end log markers from DashboardWindow/UIModel.
    markers = [
        r"Payload received on 'medtech/vitals/latest'",
        r"UIModel: vitals applied to data model",
        r"UI model updated",
    ]

    for marker in markers:
        if not ContainerLogTester.wait_for_log("clinician-ui", marker, timeout_sec=45):
            print(f"❌ FAILED: Missing clinician-ui log marker: {marker}")
            return False

    logs = ContainerLogTester.get_logs("clinician-ui")

    if "Failed to parse vital payload" in logs:
        print("❌ FAILED: clinician-ui reported vital payload parse error")
        return False

    # DATA_STALE_TIMEOUT_MS must exceed the publish interval, otherwise every
    # reading is flagged stale between updates.
    if "Vital data is stale" in logs:
        print("❌ FAILED: clinician-ui flagged vitals as stale under normal publish cadence")
        return False

    if "Telemetry Error" in logs or "Hard-failing vitals stream" in logs:
        print("❌ FAILED: clinician-ui failed closed on a contract violation")
        return False

    # The dashboard must serve the same state it logged: Connected, with vitals.
    url = os.environ.get("CLINICIAN_UI_URL", "http://localhost:8080")
    state = None
    end_time = time.time() + 30
    while time.time() < end_time:
        try:
            with urllib.request.urlopen(f"{url}/api/state", timeout=5) as resp:  # nosec B310
                state = json.loads(resp.read())
            if state.get("status") == "Connected" and state.get("vitals"):
                break
        except Exception as e:  # container may still be starting
            state = {"error": str(e)}
        time.sleep(2)
    if not state or state.get("status") != "Connected" or not state.get("vitals"):
        print(f"❌ FAILED: clinician-ui /api/state not Connected with vitals: {state}")
        return False

    try:
        with urllib.request.urlopen(f"{url}/", timeout=5) as resp:  # nosec B310
            page = resp.read().decode()
        if "MedTech Clinician Dashboard" not in page:
            print("❌ FAILED: clinician-ui dashboard page missing expected title")
            return False
    except Exception as e:
        print(f"❌ FAILED: clinician-ui dashboard page not served: {e}")
        return False

    print(f"✅ PASSED: clinician-ui consumed vitals and serves them (HR {state['vitals']['hr']})")
    return True


def test_contract_alignment():
    """Publisher, edge-analytics and clinician-ui must agree on the vitals contract.

    Service CI is isolated from other repos, so a contract-version mismatch between
    real images is caught here: the published payload carries a SemVer version and no
    consumer may report rejecting it.
    """
    print("\n🤝 Test: Vitals contract alignment across services")
    print("-" * 50)

    vital_data = MQTTTester.subscribe_topic("medtech/vitals/latest", timeout_sec=VITALS_WAIT_S)
    version = json.loads(vital_data).get("version") if vital_data else None
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        print(f"❌ FAILED: published vitals lack a SemVer 'version': {version!r}")
        return False

    rejections = {
        "edge-analytics": r"Vitals contract version incompatible|Schema version mismatch",
        "clinician-ui": r"Failed to parse vital payload|Telemetry Error|Hard-failing vitals stream",
    }
    for container, pattern in rejections.items():
        match = re.search(pattern, ContainerLogTester.get_logs(container))
        if match:
            print(f"❌ FAILED: {container} rejected vitals v{version}: {match.group(0)}")
            return False

    print(f"✅ PASSED: all services accept vitals contract v{version}")
    return True


def main():
    """Run all integration tests."""
    print("=" * 50)
    print("MedTech Integration Test Suite")
    print("=" * 50)
    
    try:
        MQTTTester.ensure_client_image()
    except (subprocess.SubprocessError, OSError) as e:
        print(f"❌ FAILED: cannot pull {MQTT_CLIENT_IMAGE}: {e}")
        return 1

    tests = [
        test_vitals_flow,
        test_analytics_flow,
        test_prediction_status,
        test_alarm_state,
        test_end_to_end,
        test_latency,
        test_clinician_ui_flow,
        test_contract_alignment,
    ]
    
    results = []
    for test_func in tests:
        try:
            result = test_func()
            results.append(result)
        except Exception as e:
            print(f"❌ EXCEPTION in {test_func.__name__}: {e}")
            results.append(False)
    
    # Summary
    print("\n" + "=" * 50)
    print("Test Summary")
    print("=" * 50)
    passed = sum(results)
    total = len(results)
    print(f"Passed: {passed}/{total}")
    
    if all(results):
        print("\n✅ All integration tests PASSED!")
        return 0
    else:
        print("\n❌ Some integration tests FAILED!")
        return 1


if __name__ == "__main__":
    sys.exit(main())