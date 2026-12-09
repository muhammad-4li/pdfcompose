"""
PDF composition and field-detection HTTP service, intended to run on a private
network and be called only by trusted host applications (never exposed publicly).

Four responsibilities:
  - POST /rasterize       -> fast PDF page -> PNG conversion (PyMuPDF).
  - POST /page-dimensions -> cheap, render-free PDF page width/height lookup (reads
    each page's own MediaBox via PyMuPDF, no get_pixmap() rasterization at all),
    so a caller can record real page sizes at document-creation time.
  - POST /detect          -> CV-based form field detection (FFDetr/RFDETR, see
    detector.py) on a rasterized page image, used as a fallback for PDFs with
    no native AcroForm fields.
  - POST /compose         -> builds the final PDF (optionally digitally signed)
    by drawing every submitted element natively onto each page's own content
    stream — see pdf_compose.py/elements.py. Responds synchronously, or with a
    202 + job_id and an asynchronous callback when composition is slow.

Every endpoint except /health requires an HMAC-signed X-Internal-Token header.
"""
import asyncio
import hashlib
import hmac
import io
import logging
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import fitz  # PyMuPDF
import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from PIL import Image

from . import callback as compose_callback
from .manifest import ComposeManifest
from .pdf_compose import ComposeError, ComposeTimeoutError, compose_document

INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

# An unset INTERNAL_TOKEN must not silently disable auth on every endpoint
# (including /compose — arbitrary URL fetch + document signing). The service
# fails closed (503) by default; this is the explicit local-development
# opt-out, never a default.
ALLOW_INSECURE_NO_TOKEN = os.environ.get("ALLOW_INSECURE_NO_TOKEN") == "1"

# Soft time budget the sync path gets before /compose switches to the
# async/callback shape — see the module docstring on pdf_compose.py.
SYNC_COMPOSE_BUDGET_SECONDS = float(os.environ.get("SYNC_COMPOSE_BUDGET_SECONDS", "8"))

# Neither FastAPI nor uvicorn bound request body size by default, and this
# service is meant to run on a private network with no proxy in front of it
# to enforce a limit instead. 100MB matches
# pdf_compose.py's _MAX_ASSET_BYTES default: a legitimate manifest can carry
# inline base64 signature/image data directly in the body, not just small
# metadata, so this needs the same headroom.
MAX_REQUEST_BODY_BYTES = int(os.environ.get("MAX_REQUEST_BODY_BYTES", str(100 * 1024 * 1024)))


class _HealthCheckLogFilter(logging.Filter):
    """Drops uvicorn access-log lines for /health so frequent liveness/readiness
    polling doesn't spam logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_HealthCheckLogFilter())

logger = logging.getLogger(__name__)

# How far a token's embedded timestamp may drift from wall-clock time before
# it's rejected — bounds how long a captured header value stays replayable.
TOKEN_MAX_SKEW_SECONDS = 60


class MaxBodySizeMiddleware:
    """Raw ASGI middleware (not Starlette's BaseHTTPMiddleware, which buffers
    the whole body internally regardless — defeats the point of checking
    before parsing) — rejects on the declared Content-Length before FastAPI/
    Pydantic ever reads the body.

    Known, accepted gap: this checks the declared header, not actual bytes
    received, so a request using chunked transfer-encoding with no
    Content-Length bypasses it. A fully airtight version would cap bytes as
    they arrive via `receive()`, which is meaningfully more complex for a
    service meant for a private network and already bounded by manifest.py's
    max_length caps and pdf_compose.py's per-asset streaming cap — a real
    first line of defense, not the only one.
    """

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            content_length = headers.get(b"content-length")
            declared_bytes = None
            if content_length is not None:
                try:
                    declared_bytes = int(content_length)
                except ValueError:
                    pass  # malformed header: skip the pre-check, let downstream body handling apply
            if declared_bytes is not None and declared_bytes > self.max_bytes:
                logger.warning(
                    "rejecting request: body of %s bytes exceeds %s byte limit (path=%s)",
                    content_length.decode(), self.max_bytes, scope.get("path"),
                )
                response = JSONResponse(
                    {"detail": f"request body exceeds {self.max_bytes} bytes"},
                    status_code=413,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


app = FastAPI(title="pdfcompose-service")
app.add_middleware(MaxBodySizeMiddleware, max_bytes=MAX_REQUEST_BODY_BYTES)


@app.exception_handler(RequestValidationError)
async def _log_request_validation_errors(request: Request, exc: RequestValidationError):
    """A manifest that fails Pydantic validation (e.g. a table cell/header
    that isn't a real string — see manifest.py's TableConfig coercions)
    never reaches the /compose route function at all — FastAPI's default
    handler returns the 422 before any of that function's own logging runs.
    That would make it the only unlogged failure point in the service: the
    rejection would be visible only to the caller, with no document_id and
    no record on this side. Logged here, then delegated to the default
    handler so the actual response shape/behavior is unchanged.
    """
    document_id = None
    try:
        body = await request.json()
        if isinstance(body, dict):
            document_id = body.get("document_id")
    except Exception:
        pass
    logger.warning(
        "request validation failed for %s (document_id=%s): %s",
        request.url.path, document_id, exc.errors(),
    )
    return await request_validation_exception_handler(request, exc)

# CPU-bound PDF composition must never run directly on the event loop —
# uvicorn is run with a single worker (Dockerfile: `--workers 1`), so a
# long fitz call in the async handler itself would stall /health, /rasterize,
# and /detect for every other concurrent request. Every /compose job runs in
# this executor instead, regardless of whether it ends up answered
# synchronously or via the async callback path.
_compose_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="compose")

# Separate, smaller pool for outbound callback delivery — a blocking HTTP
# POST with up to 3 retries and exponential backoff (up to ~90s worst case)
# must not be submitted into _compose_executor itself, or a handful of
# slow/unreachable callback receivers would occupy the only 4 CPU-bound
# compose worker threads doing nothing but network I/O, starving new
# /compose requests. Small (I/O-bound, not CPU-bound), but never zero —
# a single worker would serialize concurrent deliveries behind each other's
# backoff sleeps.
_callback_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="compose-callback")

_http_client: httpx.Client | None = None
_http_client_lock = threading.Lock()


def get_http_client() -> httpx.Client:
    # _run_compose() executes in _compose_executor (4 worker threads), so a
    # naive "if None: construct" check-then-act would be racy: two threads
    # could both observe None and both construct a client, and one instance
    # would be silently orphaned (never closed). Double-checked
    # locking: the lock is only ever taken on the (rare) first call per
    # process, not on every request.
    global _http_client
    if _http_client is None:
        with _http_client_lock:
            if _http_client is None:
                _http_client = httpx.Client()
    return _http_client


_model = None
_model_lock = threading.Lock()


def get_model():
    """Lazily-initialized singleton so the heavy torch import/model load in
    detector.load_model() only happens once per process, not per-request.

    Weights are baked into the image at build time (best-effort — see
    Dockerfile); if that failed (no network/disk space at build time), this
    lazily downloads them on first call instead. Any failure here must surface
    as a clean 503 rather than an unhandled exception/500, keeping /rasterize
    fully usable regardless of whether the ML side is available."""
    global _model
    # Same lazy-init shape as get_http_client() above.
    # /detect's handler is `async def`, so it runs on the event loop rather
    # than _compose_executor — not actually racy today. Locked anyway for
    # consistency with get_http_client()/_get_signer() and because nothing
    # here guarantees /detect stays event-loop-only forever.
    if _model is None:
        with _model_lock:
            if _model is None:
                try:
                    from .detector import load_model  # heavy import, deferred on purpose

                    _model = load_model()
                except Exception as exc:
                    logger.exception("field detection model failed to load")
                    raise HTTPException(
                        status_code=503,
                        detail=f"field detection model unavailable: {exc}",
                    ) from exc
    return _model


def _check_token(x_internal_token: str | None) -> None:
    """Verify an HMAC-signed, time-boxed token: "{timestamp}.{nonce}.{signature}".

    The caller signs a fresh timestamp+nonce per request with the shared
    secret (signature = hex HMAC-SHA256 of "{timestamp}.{nonce}"); we recompute the same
    HMAC here rather than comparing a static bearer value, so a captured
    header is only replayable within TOKEN_MAX_SKEW_SECONDS.
    """
    if not INTERNAL_TOKEN:
        if ALLOW_INSECURE_NO_TOKEN:
            return
        logger.error("rejecting request: INTERNAL_TOKEN not set (ALLOW_INSECURE_NO_TOKEN also unset)")
        raise HTTPException(status_code=503, detail="service misconfigured: INTERNAL_TOKEN not set")
    if not x_internal_token:
        logger.warning("rejecting request: missing internal token")
        raise HTTPException(status_code=401, detail="missing internal token")

    try:
        timestamp_str, nonce, signature = x_internal_token.split(".", 2)
        timestamp = int(timestamp_str)
    except ValueError:
        logger.warning(
            "rejecting request: malformed internal token (expected 3 dot-separated parts, got %d)",
            x_internal_token.count(".") + 1,
        )
        raise HTTPException(status_code=401, detail="malformed internal token")

    expected = hmac.new(
        INTERNAL_TOKEN.encode(),
        f"{timestamp_str}.{nonce}".encode(),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature):
        logger.warning("rejecting request: invalid internal token signature")
        raise HTTPException(status_code=401, detail="invalid internal token")

    if abs(time.time() - timestamp) > TOKEN_MAX_SKEW_SECONDS:
        logger.warning(
            "rejecting request: internal token expired (skew %.1fs > %ss)",
            abs(time.time() - timestamp), TOKEN_MAX_SKEW_SECONDS,
        )
        raise HTTPException(status_code=401, detail="internal token expired")


def _require_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    """FastAPI resolves every `dependencies=[Depends(...)]` entry before it
    ever validates the request body (see solve_dependencies() — the
    dependencies loop runs, and any HTTPException it raises propagates
    immediately, strictly before the `if dependant.body_params:` body-
    validation step). Used as a route-level dependency (not an in-body
    `_check_token()` call, like every other route here) specifically for
    /compose, since ComposeManifest's own model_validators can otherwise
    turn a validation error into an unauthenticated info-disclosure oracle
    once ALLOWED_ASSET_HOSTS is configured."""
    _check_token(x_internal_token)


@app.get("/health")
def health():
    # Confirms the process can serve traffic; does not force-load the ML model
    # so the rasterizer stays usable even if model loading is still warming up.
    return {"status": "ok"}


@app.post("/rasterize")
async def rasterize(
    file: UploadFile = File(...),
    page_no: int = Form(...),
    dpi: int = Form(192),
    x_internal_token: str | None = Header(default=None),
):
    _check_token(x_internal_token)

    pdf_bytes = await file.read()
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # malformed/corrupt PDF
        logger.warning("rasterize: could not open PDF (%d bytes): %s", len(pdf_bytes), exc)
        raise HTTPException(status_code=422, detail=f"could not open PDF: {exc}") from exc

    if page_no < 1 or page_no > doc.page_count:
        logger.warning(
            "rasterize: page_no %s out of range (1-%s)", page_no, doc.page_count
        )
        raise HTTPException(status_code=422, detail=f"page_no {page_no} out of range (1-{doc.page_count})")

    page = doc[page_no - 1]
    pixmap = page.get_pixmap(dpi=dpi)
    png_bytes = pixmap.tobytes("png")
    doc.close()

    return Response(content=png_bytes, media_type="image/png")


@app.post("/page-dimensions")
async def page_dimensions(
    file: UploadFile = File(...),
    dpi: int = Form(96),
    x_internal_token: str | None = Header(default=None),
):
    """Return every page's width/height (pixels, at the requested dpi) without
    rendering a single pixel — reads each page's own MediaBox size (points, 1/72")
    via PyMuPDF and scales it, so this stays cheap even for large/many-page PDFs.
    Cannot open a password-protected PDF (no password is accepted here) — callers
    are expected to only call this once a PDF is already known to be readable."""
    _check_token(x_internal_token)

    pdf_bytes = await file.read()
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # malformed/corrupt/still-encrypted PDF
        logger.warning("page-dimensions: could not open PDF (%d bytes): %s", len(pdf_bytes), exc)
        raise HTTPException(status_code=422, detail=f"could not open PDF: {exc}") from exc

    scale = dpi / 72
    pages = [
        {
            "page_no": page_no,
            "width": round(doc[page_no - 1].rect.width * scale),
            "height": round(doc[page_no - 1].rect.height * scale),
        }
        for page_no in range(1, doc.page_count + 1)
    ]
    page_count = doc.page_count
    doc.close()

    return JSONResponse({"page_count": page_count, "pages": pages})


@app.post("/detect")
async def detect(
    image: UploadFile = File(...),
    pdf: UploadFile | None = File(default=None),
    page_no: int | None = Form(default=None),
    x_internal_token: str | None = Header(default=None),
):
    _check_token(x_internal_token)

    image_bytes = await image.read()
    model = get_model()
    boxes = model.detect(image_bytes)  # [{class, bbox_px: {x,y,w,h}, confidence}, ...]

    # `pdf`/`page_no` are optional: label lookup is a best-effort enhancement
    # (see labeler.py) for inferring a more specific field type than the CV
    # model's 3 raw classes distinguish — detection itself works fine
    # without them, so any caller not needing this can omit both.
    if pdf is not None and page_no is not None:
        from .labeler import find_labels  # deferred: only needed on this branch

        pdf_bytes = await pdf.read()
        dims = Image.open(io.BytesIO(image_bytes))
        labels = find_labels(pdf_bytes, page_no, dims.width, dims.height, boxes)
        for box, label in zip(boxes, labels):
            box["label_text"] = label
    else:
        for box in boxes:
            box["label_text"] = None

    return JSONResponse({"fields": boxes})


def _run_compose(manifest: ComposeManifest) -> tuple[bytes, str | None, list[str]]:
    """The actual blocking work item submitted to _compose_executor — never
    called directly from the async request handler."""
    return compose_document(manifest, get_http_client())


def _dispatch_async_callback(future: "asyncio.Future", manifest: ComposeManifest, job_id: str) -> None:
    """Registered as the compose future's completion callback once the sync
    budget has already been exceeded. May run either on the event loop thread
    (the common case for an asyncio.Future's done-callback) or, if the future
    had already finished by the time this was registered, synchronously in
    the caller's own thread — either way this itself always re-dispatches the
    actual work into the executor, guaranteeing the (blocking) callback HTTP
    POST never runs on the event loop thread."""

    def _deliver():
        try:
            pdf_bytes, result_hash, skipped_elements = future.result()
        except Exception as exc:
            logger.exception(
                "compose job failed after switching to async, job_id=%s", job_id
            )
            if manifest.callback_url:
                compose_callback.deliver_failure(
                    manifest.callback_url, manifest.callback_token, job_id, str(exc)
                )
            return
        compose_callback.deliver(
            manifest.callback_url, manifest.callback_token, job_id, pdf_bytes, result_hash,
            skipped_elements,
        )

    _callback_executor.submit(_deliver)


@app.post("/compose", dependencies=[Depends(_require_internal_token)])
async def compose(manifest: ComposeManifest):
    """Builds the final PDF for a document/preview from a manifest (see
    manifest.py). Responds synchronously (200, raw PDF bytes) when composition
    finishes within SYNC_COMPOSE_BUDGET_SECONDS; otherwise responds
    immediately with 202 + a job_id and delivers the result to
    manifest.callback_url when done (see callback.py) — the sync-vs-async
    decision is made here, on the Python side, not dictated by the caller.
    """
    loop = asyncio.get_event_loop()
    future = loop.run_in_executor(_compose_executor, _run_compose, manifest)

    # asyncio.wait_for() calls .cancel() on whatever it's awaiting the moment
    # it times out. For a plain asyncio.Future (what run_in_executor returns),
    # .cancel() immediately flips it to CANCELLED for good — even though the
    # thread-pool job behind it keeps running and may finish successfully
    # moments later. Without shield(), re-awaiting `future` below would raise
    # CancelledError instantly instead of ever seeing that real result (this
    # was confirmed live: concurrent /compose calls that pushed a job past
    # SYNC_COMPOSE_BUDGET_SECONDS reliably 500'd with exactly that traceback).
    # asyncio.shield() interposes a wrapper task that absorbs wait_for's
    # cancellation instead, leaving `future` itself untouched and still
    # awaitable for its real result.
    try:
        pdf_bytes, result_hash, skipped_elements = await asyncio.wait_for(
            asyncio.shield(future), timeout=SYNC_COMPOSE_BUDGET_SECONDS
        )
    except asyncio.TimeoutError:
        if not manifest.callback_url:
            # No callback configured — there's no other way to deliver the
            # result, so fall back to waiting synchronously regardless of
            # budget rather than dropping the request's only response path.
            try:
                pdf_bytes, result_hash, skipped_elements = await future
            except ComposeTimeoutError as exc:
                logger.error(
                    "compose exceeded hard timeout (no callback_url, sync fallback) (document_id=%s): %s",
                    manifest.document_id, exc,
                )
                raise HTTPException(status_code=504, detail=str(exc)) from exc
            except ComposeError as exc:
                logger.warning(
                    "compose rejected manifest (no callback_url, sync fallback) (document_id=%s): %s",
                    manifest.document_id, exc,
                )
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            except Exception as exc:
                logger.exception(
                    "compose failed unexpectedly (no callback_url, sync fallback) (document_id=%s)",
                    manifest.document_id,
                )
                raise HTTPException(status_code=500, detail="compose failed") from exc
        else:
            job_id = uuid.uuid4().hex
            # The underlying executor job keeps running in the thread pool
            # even though we stop awaiting it here — this callback is what
            # fires once that job actually finishes (future was shielded
            # above, so it's still a live, un-cancelled awaitable/future).
            future.add_done_callback(
                lambda fut: _dispatch_async_callback(fut, manifest, job_id)
            )
            return JSONResponse({"job_id": job_id, "status": "processing"}, status_code=202)
    except ComposeTimeoutError as exc:
        logger.error("compose exceeded hard timeout (document_id=%s): %s", manifest.document_id, exc)
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except ComposeError as exc:
        logger.warning("compose rejected manifest (document_id=%s): %s", manifest.document_id, exc)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        # Backstop for anything outside the element-drawing path (which
        # already isolates per-element failures — see compose_document())
        # and outside every existing ComposeError-wrapped case.
        # Should rarely fire; exists so no future unexpected exception ever
        # becomes an unlogged bare 500 again.
        logger.exception("compose failed unexpectedly (document_id=%s)", manifest.document_id)
        raise HTTPException(status_code=500, detail="compose failed") from exc

    headers = {"X-Page-Count": str(len(manifest.pages))}
    if result_hash:
        headers["X-Result-Sha256"] = result_hash
    if skipped_elements:
        headers["X-Compose-Warnings"] = "; ".join(
            f"element_skipped:{s}" for s in skipped_elements
        )
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
