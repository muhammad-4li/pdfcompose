import httpx
import pytest

from app import callback


@pytest.fixture(autouse=True)
def _no_real_sleep(monkeypatch):
    """Patches out callback.py's real time.sleep() backoff for every test in
    this file (so retry tests stay fast) — the returned list records every
    sleep duration requested, for tests that want to assert on it."""
    calls = []
    monkeypatch.setattr(callback.time, "sleep", lambda seconds: calls.append(seconds))
    return calls


class _FakeResponse:
    def raise_for_status(self):
        pass


class _RaisingClient:
    """Every .post() raises httpx.HTTPError — simulates a fully unreachable
    callback endpoint, exercising deliver()'s retry-then-give-up path."""

    def __init__(self, calls: list):
        self._calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def post(self, url, headers=None, files=None, data=None):
        self._calls.append({"url": url, "headers": headers, "files": files, "data": data})
        raise httpx.HTTPError("connection refused")


class _SucceedingClient:
    def __init__(self, calls: list):
        self._calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def post(self, url, headers=None, files=None, data=None):
        self._calls.append({"url": url, "headers": headers, "files": files, "data": data})
        return _FakeResponse()


class _FailThenSucceedClient:
    def __init__(self, calls: list, fail_times: int):
        self._calls = calls
        self._fail_times = fail_times

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def post(self, url, headers=None, files=None, data=None):
        self._calls.append({"url": url, "headers": headers, "files": files, "data": data})
        if len(self._calls) <= self._fail_times:
            raise httpx.HTTPError("timeout")
        return _FakeResponse()


def test_deliver_sends_all_optional_headers_when_given(monkeypatch):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _SucceedingClient(calls))

    callback.deliver(
        "http://callback.example/callback", "cb-token", "job1", b"%PDF-bytes", "deadbeef", ["signature:sig1"],
    )

    assert len(calls) == 1
    headers = calls[0]["headers"]
    assert headers["X-Callback-Token"] == "cb-token"
    assert headers["X-Result-Sha256"] == "deadbeef"
    assert headers["X-Compose-Warnings"] == "element_skipped:signature:sig1"
    assert calls[0]["data"] == {"job_id": "job1"}
    assert calls[0]["files"] == {"file": ("document.pdf", b"%PDF-bytes", "application/pdf")}


def test_deliver_omits_optional_headers_when_not_given(monkeypatch):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _SucceedingClient(calls))

    callback.deliver("http://callback.example/callback", None, "job1", b"%PDF-bytes", None, None)

    headers = calls[0]["headers"]
    assert "X-Callback-Token" not in headers
    assert "X-Result-Sha256" not in headers
    assert "X-Compose-Warnings" not in headers


def test_deliver_retries_up_to_max_attempts_then_gives_up(monkeypatch):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _RaisingClient(calls))

    callback.deliver("http://callback.example/callback", None, "job1", b"%PDF-bytes", None, None)

    assert len(calls) == callback._MAX_ATTEMPTS


def test_deliver_stops_retrying_once_a_call_succeeds(monkeypatch):
    calls = []
    monkeypatch.setattr(
        callback.httpx, "Client", lambda timeout: _FailThenSucceedClient(calls, fail_times=1)
    )

    callback.deliver("http://callback.example/callback", None, "job1", b"%PDF-bytes", None, None)

    assert len(calls) == 2


def test_deliver_backs_off_between_retries_but_not_after_the_last(monkeypatch, _no_real_sleep):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _RaisingClient(calls))

    callback.deliver("http://callback.example/callback", None, "job1", b"%PDF-bytes", None, None)

    # 3 attempts -> 2 sleeps, between attempt 1->2 and 2->3, exponential
    # (2s, 4s) — none after the 3rd/last attempt, since there's nothing left
    # to wait for at that point.
    assert _no_real_sleep == [2, 4]


def test_deliver_does_not_sleep_when_first_attempt_succeeds(monkeypatch, _no_real_sleep):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _SucceedingClient(calls))

    callback.deliver("http://callback.example/callback", None, "job1", b"%PDF-bytes", None, None)

    assert _no_real_sleep == []


def test_deliver_failure_posts_job_id_and_error(monkeypatch):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _SucceedingClient(calls))

    callback.deliver_failure("http://callback.example/callback", "cb-token", "job1", "compose blew up")

    assert len(calls) == 1
    assert calls[0]["data"] == {"job_id": "job1", "error": "compose blew up"}
    assert calls[0]["headers"]["X-Callback-Token"] == "cb-token"


def test_deliver_failure_swallows_http_errors(monkeypatch):
    calls = []
    monkeypatch.setattr(callback.httpx, "Client", lambda timeout: _RaisingClient(calls))

    callback.deliver_failure("http://callback.example/callback", None, "job1", "boom")  # must not raise

    assert len(calls) == 1
