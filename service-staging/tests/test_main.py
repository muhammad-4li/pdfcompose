import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

import app.main as main
from conftest import _signed_token


# An unset INTERNAL_TOKEN must not silently disable auth on every endpoint.
# It fails closed (503) by default; ALLOW_INSECURE_NO_TOKEN=1 is
# the explicit local-dev opt-out. Both globals are read once at import time,
# so tests patch the already-imported module attributes directly rather than
# monkeypatch.setenv (which wouldn't take effect post-import).
def test_unset_token_fails_closed_by_default(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "")
    monkeypatch.setattr(main, "ALLOW_INSECURE_NO_TOKEN", False)

    with pytest.raises(HTTPException) as exc_info:
        main._check_token(None)

    assert exc_info.value.status_code == 503


def test_unset_token_allowed_with_explicit_insecure_opt_out(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "")
    monkeypatch.setattr(main, "ALLOW_INSECURE_NO_TOKEN", True)

    main._check_token(None)  # must not raise
    main._check_token("anything")  # must not raise regardless of header content


def test_missing_header_when_token_configured_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")
    monkeypatch.setattr(main, "ALLOW_INSECURE_NO_TOKEN", False)

    with pytest.raises(HTTPException) as exc_info:
        main._check_token(None)

    assert exc_info.value.status_code == 401


def test_malformed_header_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    with pytest.raises(HTTPException) as exc_info:
        main._check_token("not-a-valid-token-shape")

    assert exc_info.value.status_code == 401


def test_wrong_signature_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    forged = _signed_token("wrong-secret")

    with pytest.raises(HTTPException) as exc_info:
        main._check_token(forged)

    assert exc_info.value.status_code == 401


def test_expired_timestamp_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    expired = _signed_token("secret", timestamp=int(time.time()) - (main.TOKEN_MAX_SKEW_SECONDS + 30))

    with pytest.raises(HTTPException) as exc_info:
        main._check_token(expired)

    assert exc_info.value.status_code == 401


def test_valid_signed_token_is_accepted(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    valid = _signed_token("secret")

    main._check_token(valid)  # must not raise


# get_http_client()/get_model() are lazy globals guarded by a lock, because
# _compose_executor's 4 worker threads could otherwise both observe None and
# both construct, silently orphaning one. A slow fake
# constructor widens the race window so these tests fail reliably if the
# lock is ever removed, rather than only occasionally.


def test_get_http_client_constructs_only_once_under_concurrent_calls(monkeypatch):
    monkeypatch.setattr(main, "_http_client", None)
    construction_count = []

    class _SlowClient:
        def __init__(self):
            time.sleep(0.05)
            construction_count.append(1)

    monkeypatch.setattr(main.httpx, "Client", _SlowClient)
    barrier = threading.Barrier(8)

    def _call(_):
        barrier.wait()
        return main.get_http_client()

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(_call, range(8)))

    assert len(construction_count) == 1
    assert len({id(r) for r in results}) == 1


def test_get_model_constructs_only_once_under_concurrent_calls(monkeypatch):
    monkeypatch.setattr(main, "_model", None)
    construction_count = []

    def _fake_load_model():
        time.sleep(0.05)
        construction_count.append(1)
        return "the-model"

    # get_model() does `from .detector import load_model` inside the
    # function body (a deliberately deferred heavy import) — injecting a
    # fake module into sys.modules lets this test exercise the lock without
    # actually importing torch/rfdetr.
    fake_detector = types.ModuleType("app.detector")
    fake_detector.load_model = _fake_load_model
    monkeypatch.setitem(sys.modules, "app.detector", fake_detector)
    barrier = threading.Barrier(8)

    def _call(_):
        barrier.wait()
        return main.get_model()

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(_call, range(8)))

    assert len(construction_count) == 1
    assert set(results) == {"the-model"}
