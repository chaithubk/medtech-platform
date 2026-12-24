import pytest

import integration_test as it


def sample(inference_ms=2.0, end_to_end_ms=40):
    return {"model_latency_ms": inference_ms, "vitals_timestamp": 1_000}, 1_000 + end_to_end_ms


def run(monkeypatch, samples):
    monkeypatch.setattr(it.MQTTTester, "timed_messages", staticmethod(lambda *_: samples))
    return it.test_latency()


def test_passes_within_the_limits(monkeypatch):
    assert run(monkeypatch, [sample()] * it.LATENCY_SAMPLES) is True


@pytest.mark.parametrize(
    "samples",
    [
        [],
        [sample()] * (it.LATENCY_SAMPLES - 1),
        [sample(), sample(), sample(inference_ms=it.MAX_INFERENCE_MS)],
        [sample(), sample(), sample(end_to_end_ms=it.MAX_END_TO_END_MS)],
        [sample(), sample(), sample(end_to_end_ms=-1)],
    ],
    ids=["no predictions", "too few", "slow inference", "slow end to end", "clock mismatch"],
)
def test_fails_outside_the_limits(monkeypatch, samples):
    assert run(monkeypatch, samples) is False
