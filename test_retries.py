import pytest
import requests

import pipeline


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def make_get(outcomes):
    """Fake requests.get that returns or raises each outcome in turn and counts calls."""
    calls = []

    def get(url, params, timeout):
        outcome = outcomes[len(calls)]
        calls.append(url)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)

    return get, calls


def call(get, sleeps):
    return pipeline.get_with_retries("https://example.com", {}, get=get, sleep=sleeps.append)


def test_success_on_first_try_does_not_wait():
    get, calls = make_get([200])
    sleeps = []
    assert call(get, sleeps).status_code == 200
    assert len(calls) == 1
    assert sleeps == []


def test_retries_server_error_then_succeeds():
    get, calls = make_get([503, 200])
    sleeps = []
    assert call(get, sleeps).status_code == 200
    assert len(calls) == 2
    assert sleeps == [1.0]


def test_retries_connection_error_then_succeeds():
    get, calls = make_get([requests.ConnectionError("network down"), 200])
    sleeps = []
    assert call(get, sleeps).status_code == 200
    assert sleeps == [1.0]


def test_gives_up_after_max_retries_with_exponential_backoff():
    get, calls = make_get([503, 503, 503, 503])
    sleeps = []
    with pytest.raises(requests.HTTPError):
        call(get, sleeps)
    assert len(calls) == pipeline.MAX_RETRIES + 1
    assert sleeps == [1.0, 2.0, 4.0]


def test_does_not_retry_client_error():
    get, calls = make_get([404])
    sleeps = []
    with pytest.raises(requests.HTTPError):
        call(get, sleeps)
    assert len(calls) == 1
    assert sleeps == []