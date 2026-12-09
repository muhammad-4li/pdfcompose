"""Moved from the library tests: request-size middleware belongs to the HTTP service."""
import asyncio

from app.main import MaxBodySizeMiddleware


def test_max_body_size_middleware_rejects_oversized_content_length():
    calls = []

    async def inner_app(scope, receive, send):
        calls.append(scope)

    middleware = MaxBodySizeMiddleware(inner_app, max_bytes=100)
    scope = {"type": "http", "headers": [(b"content-length", b"200")]}
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    asyncio.run(middleware(scope, receive, send))

    assert calls == []  # inner app (and therefore all of FastAPI/Pydantic) never invoked
    assert sent[0]["type"] == "http.response.start"
    assert sent[0]["status"] == 413


def test_max_body_size_middleware_allows_content_under_cap():
    calls = []

    async def inner_app(scope, receive, send):
        calls.append(scope)

    middleware = MaxBodySizeMiddleware(inner_app, max_bytes=100)
    scope = {"type": "http", "headers": [(b"content-length", b"50")]}

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        pass

    asyncio.run(middleware(scope, receive, send))

    assert calls == [scope]


def test_max_body_size_middleware_malformed_content_length_falls_through():
    # A non-numeric Content-Length (garbage from a misbehaving proxy/client)
    # must not raise an unhandled ValueError before FastAPI's own exception
    # handling is in scope — skip the pre-check instead, same
    # as a missing header.
    calls = []

    async def inner_app(scope, receive, send):
        calls.append(scope)

    middleware = MaxBodySizeMiddleware(inner_app, max_bytes=100)
    scope = {"type": "http", "headers": [(b"content-length", b"12,34")]}

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        pass

    asyncio.run(middleware(scope, receive, send))  # must not raise

    assert calls == [scope]
