"""Schemas come from the pinned contract commit. Needs no stack and no network."""

import hashlib
import io
import urllib.error

import pytest

import contract

VITALS = "medtech/vitals/latest"
CONTENT = b'{"type": "object"}'


@pytest.fixture
def github(monkeypatch, tmp_path):
    """An empty cache and a fake GitHub that gives the queued answers in order."""
    answers, urls = [], []

    def urlopen(url, timeout):
        urls.append(url)
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(url, answer, "error", None, None)
        return io.BytesIO(answer)

    monkeypatch.setattr(contract.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(contract.time, "sleep", lambda _: None)
    monkeypatch.setattr(contract, "CACHE", tmp_path)
    monkeypatch.setitem(contract.PIN["sha256"], contract.PIN["schemas"][VITALS], hashlib.sha256(CONTENT).hexdigest())
    return answers, urls


def test_downloads_the_pinned_commit_once(github):
    answers, urls = github
    answers.append(CONTENT)
    assert contract.schema(VITALS) == contract.schema(VITALS) == {"type": "object"}
    assert len(urls) == 1
    assert f"/{contract.PIN['commit_sha']}/schemas/vitals/" in urls[0]


def test_retries_a_short_outage(github):
    answers, urls = github
    answers += [503, 503, CONTENT]
    assert contract.schema(VITALS) == {"type": "object"}
    assert len(urls) == 3


def test_a_long_outage_fails_with_the_reason(github):
    answers, _ = github
    answers += [503] * (len(contract.RETRY_DELAYS_S) + 1)
    with pytest.raises(RuntimeError, match="503.*GitHub is not reachable"):
        contract.schema(VITALS)


def test_a_wrong_pin_fails_at_once(github):
    answers, urls = github
    answers.append(404)
    with pytest.raises(RuntimeError, match="check commit_sha"):
        contract.schema(VITALS)
    assert len(urls) == 1


def test_a_download_with_another_hash_is_refused(github, tmp_path):
    answers, _ = github
    answers.append(b"{}")
    with pytest.raises(RuntimeError, match="vitals.schema.json: SHA-256 .* is not the pinned"):
        contract.schema(VITALS)
    assert not list(tmp_path.rglob("*.json"))


def test_a_changed_local_file_is_replaced(github, tmp_path):
    answers, urls = github
    answers += [CONTENT, CONTENT]
    contract.schema(VITALS)
    next(tmp_path.rglob("*.json")).write_bytes(b"{}")
    assert contract.schema(VITALS) == {"type": "object"}
    assert len(urls) == 2
