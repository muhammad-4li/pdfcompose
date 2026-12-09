"""Shared test helpers — fake I/O stand-ins and manifest builders reused
across the test_*.py modules. Plain functions/classes, not pytest fixtures:
every call site already calls these directly (e.g. `_valid_pdf_bytes()`),
so keeping them as importable helpers avoids threading fixture params
through every existing test.
"""
import base64
import hashlib
import hmac
import io
import os
import time

import pymupdf as fitz
import pytest
from PIL import Image

from pdfcompose import fonts
from pdfcompose.schema import ComposeManifest, ElementIn, FileSource, PageIn

_FONT_AVAILABLE = all(
    os.path.exists(filepath)
    for variants in fonts.FONT_REGISTRY.values()
    for _, filepath in variants.values()
)
_requires_font = pytest.mark.skipif(
    not _FONT_AVAILABLE,
    reason="bundled font files are missing from src/pdfcompose/fonts/data",
)


def _valid_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.draw_rect(fitz.Rect(0, 0, 10, 10), fill=(0, 0, 0))  # non-empty content stream
    data = doc.tobytes()
    doc.close()
    return data


def _valid_png_data_uri() -> str:
    img = Image.new("RGB", (10, 10), color="red")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


class _FakeStreamResponse:
    def __init__(self, content: bytes, chunk_size: int = 8192):
        self._content = content
        self._chunk_size = chunk_size
        self.chunks_yielded = 0

    def raise_for_status(self):
        pass

    def iter_bytes(self):
        for i in range(0, len(self._content), self._chunk_size):
            self.chunks_yielded += 1
            yield self._content[i:i + self._chunk_size]


class _FakeStreamContextManager:
    def __init__(self, response: _FakeStreamResponse):
        self._response = response

    def __enter__(self):
        return self._response

    def __exit__(self, *exc_info):
        return False


class _FakeHttpClient:
    """Stands in for httpx.Client — compose_document() only ever calls
    .stream("GET", url, timeout=...) on it, keyed by FileSource.url."""

    def __init__(self, url_to_bytes: dict[str, bytes], chunk_size: int = 8192):
        self._responses = {
            url: _FakeStreamResponse(content, chunk_size) for url, content in url_to_bytes.items()
        }

    def stream(self, method, url, timeout=None):
        return _FakeStreamContextManager(self._responses[url])


def _manifest(
    elements: list[ElementIn], source_url: str = "pdf://source", **manifest_kwargs
) -> ComposeManifest:
    return ComposeManifest(
        document_id="doc1",
        files={"f1": FileSource(type="pdf", url=source_url)},
        pages=[PageIn(source_file_id="f1", width_px=200, height_px=200, elements=elements)],
        want_hash=False,
        **manifest_kwargs,
    )


def _signed_token(secret: str, timestamp: int | None = None, nonce: str = "abc123") -> str:
    ts = str(timestamp if timestamp is not None else int(time.time()))
    signature = hmac.new(secret.encode(), f"{ts}.{nonce}".encode(), hashlib.sha256).hexdigest()
    return f"{ts}.{nonce}.{signature}"
