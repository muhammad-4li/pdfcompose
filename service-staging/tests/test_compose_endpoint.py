"""HTTP-level contract tests for POST /compose — status-code mapping
(401/422/500/504/202/200) and the sync-vs-async handoff, driven through a
real fastapi.testclient.TestClient rather than calling internal functions
directly (see tests/test_main.py for the token-check unit tests and
tests/test_pdf_compose.py/test_signing.py/test_elements.py for
compose_document()'s own behaviour). `main._run_compose` is monkeypatched in
most cases so these tests exercise the endpoint's own request handling —
auth, validation, timeout/error mapping, response shaping — without needing
a real reachable source-file URL.
"""
import threading
import time

from fastapi.testclient import TestClient

import app.main as main
from app import manifest as manifest_mod
from app.pdf_compose import ComposeError, ComposeTimeoutError
from conftest import _manifest, _signed_token

client = TestClient(main.app)


def _auth_headers(secret="secret"):
    return {"X-Internal-Token": _signed_token(secret)}


def _valid_manifest_body(**overrides):
    body = {
        "document_id": "doc1",
        "files": {"f1": {"type": "pdf", "url": "https://example.test/source.pdf"}},
        "pages": [{"source_file_id": "f1", "width_px": 200, "height_px": 200, "elements": []}],
        "want_hash": False,
    }
    body.update(overrides)
    return body


def test_missing_token_returns_401(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")
    monkeypatch.setattr(main, "ALLOW_INSECURE_NO_TOKEN", False)

    response = client.post("/compose", json=_valid_manifest_body())

    assert response.status_code == 401


def test_missing_token_returns_401_even_with_allowlist_rejected_body(monkeypatch):
    # Auth must run before body validation. Otherwise an
    # unauthenticated caller could distinguish a 401 from a 422 "host not in
    # allowlist" and use that to enumerate allowlisted internal hostnames
    # once ALLOWED_ASSET_HOSTS is configured — without ever
    # needing a valid token.
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")
    monkeypatch.setattr(main, "ALLOW_INSECURE_NO_TOKEN", False)
    monkeypatch.setattr(manifest_mod, "_ALLOWED_ASSET_HOSTS", {"good.example"})

    body = _valid_manifest_body(files={"f1": {"type": "pdf", "url": "https://evil.example/source.pdf"}})
    response = client.post("/compose", json=body)  # no auth header at all

    assert response.status_code == 401
    assert "allowlist" not in response.text


def test_malformed_manifest_returns_422_unknown_source_file_id(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    body = _valid_manifest_body(
        pages=[{"source_file_id": "nonexistent", "width_px": 200, "height_px": 200, "elements": []}]
    )
    response = client.post("/compose", json=body, headers=_auth_headers())

    assert response.status_code == 422


def test_malformed_manifest_returns_422_missing_required_field(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    body = _valid_manifest_body()
    del body["document_id"]
    response = client.post("/compose", json=body, headers=_auth_headers())

    assert response.status_code == 422


def test_valid_manifest_fast_compose_returns_200(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")
    monkeypatch.setattr(main, "_run_compose", lambda manifest: (b"%PDF-fake-bytes", "abc123", []))

    body = _valid_manifest_body(
        pages=[
            {"source_file_id": "f1", "width_px": 200, "height_px": 200, "elements": []},
            {"source_file_id": "f1", "width_px": 200, "height_px": 200, "elements": []},
        ]
    )
    response = client.post("/compose", json=body, headers=_auth_headers())

    assert response.status_code == 200
    assert response.content == b"%PDF-fake-bytes"
    assert response.headers["X-Page-Count"] == "2"
    assert response.headers["X-Result-Sha256"] == "abc123"


def test_compose_error_returns_422(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    def _raise(manifest):
        raise ComposeError("could not open source PDF page")

    monkeypatch.setattr(main, "_run_compose", _raise)

    response = client.post("/compose", json=_valid_manifest_body(), headers=_auth_headers())

    assert response.status_code == 422


def test_compose_timeout_error_returns_504(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    def _raise(manifest):
        raise ComposeTimeoutError("compose exceeded hard timeout")

    monkeypatch.setattr(main, "_run_compose", _raise)

    response = client.post("/compose", json=_valid_manifest_body(), headers=_auth_headers())

    assert response.status_code == 504


def test_unexpected_exception_returns_500(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")

    def _raise(manifest):
        raise RuntimeError("something nobody planned for")

    monkeypatch.setattr(main, "_run_compose", _raise)

    response = client.post("/compose", json=_valid_manifest_body(), headers=_auth_headers())

    assert response.status_code == 500


def test_slow_compose_with_callback_returns_202_and_dispatches_callback(monkeypatch):
    monkeypatch.setattr(main, "INTERNAL_TOKEN", "secret")
    monkeypatch.setattr(main, "SYNC_COMPOSE_BUDGET_SECONDS", 0.05)

    def _slow_run_compose(manifest):
        time.sleep(0.3)
        return (b"%PDF-fake-bytes", "abc123", [])

    monkeypatch.setattr(main, "_run_compose", _slow_run_compose)

    delivered = threading.Event()
    delivered_args = {}

    def _fake_deliver(callback_url, callback_token, job_id, pdf_bytes, result_hash, skipped_elements):
        delivered_args.update(
            callback_url=callback_url, job_id=job_id, pdf_bytes=pdf_bytes, result_hash=result_hash,
        )
        delivered.set()

    monkeypatch.setattr(main.compose_callback, "deliver", _fake_deliver)

    body = _valid_manifest_body(callback_url="https://callback.example/callback")
    # Used as a context manager (unlike the module-level `client` above) so
    # the ASGI event loop stays alive after the response returns — otherwise
    # the loop backing the compose future's add_done_callback() is torn down
    # before the background executor job finishes, and the callback dispatch
    # this test is checking for would never fire.
    with TestClient(main.app) as ctx_client:
        response = ctx_client.post("/compose", json=body, headers=_auth_headers())

        assert response.status_code == 202
        assert "job_id" in response.json()

        assert delivered.wait(timeout=2), "callback was never dispatched"

    assert delivered_args["callback_url"] == "https://callback.example/callback"
    assert delivered_args["pdf_bytes"] == b"%PDF-fake-bytes"


def test_callback_delivery_uses_a_separate_executor_from_compose(monkeypatch):
    # Callback delivery (blocking HTTP POST, up to ~90s worst
    # case with retries/backoff) must not compete with compose jobs for the
    # same fixed-size, CPU-bound-sized _compose_executor thread pool.
    assert main._callback_executor is not main._compose_executor

    class _FakeFuture:
        def result(self):
            return (b"%PDF-fake-bytes", "abc123", [])

    submitted_to = []
    real_submit = main._callback_executor.submit

    def _tracking_submit(fn, *args, **kwargs):
        submitted_to.append("callback")
        return real_submit(fn, *args, **kwargs)

    monkeypatch.setattr(main._callback_executor, "submit", _tracking_submit)
    monkeypatch.setattr(main._compose_executor, "submit", lambda *a, **kw: submitted_to.append("compose"))
    monkeypatch.setattr(main.compose_callback, "deliver", lambda *a, **kw: None)

    manifest = _manifest([], callback_url="https://callback.example/callback")
    main._dispatch_async_callback(_FakeFuture(), manifest, "job1")

    assert submitted_to == ["callback"]
