"""The latency steps must fail outside their limits. Needs no stack."""

import pytest

from harness import latency_failures

LIMITS = {"end_to_end_limit_ms": 500, "inference_limit_ms": 100}


def sample(inference_ms=2.0, end_to_end_ms=40):
    return {"model_latency_ms": inference_ms, "vitals_timestamp": 1_000}, 1_000 + end_to_end_ms


def test_passes_within_the_limits():
    assert latency_failures([sample()] * 3, **LIMITS) == []


@pytest.mark.parametrize(
    "samples",
    [
        [],
        [sample(), sample(inference_ms=100)],
        [sample(), sample(end_to_end_ms=500)],
        [sample(), sample(end_to_end_ms=-1)],
    ],
    ids=["no predictions", "slow inference", "slow end to end", "clock mismatch"],
)
def test_fails_outside_the_limits(samples):
    assert latency_failures(samples, **LIMITS)
