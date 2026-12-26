"""
Core compose orchestration: builds one destination PDF from a ComposeManifest
by, per page, placing the source content (a real PDF page via show_pdf_page —
or a full-bleed image), applying the page's own rotation, then drawing every
element directly onto that page's content stream (elements.py). This module
is pure/synchronous (safe to run inside a thread executor); response shaping
and any callback delivery belong to the HTTP layer.

show_pdf_page() does NOT preserve a source page's own /Annots (link
annotations, and by the same mechanism — they live in the same array —
AcroForm widget fields too): it is a content-stream-only embed. AcroForm
widget fields are intentionally not carried over; they do not survive as
live PDF fields in the composed output. Hyperlink annotations ARE recovered
— see _copy_link_annotations() below.
"""
import hashlib
import logging
import time
from dataclasses import dataclass, field

import httpx
import pymupdf as fitz

from ._links import _copy_link_annotations, _remap_link_rect  # noqa: F401  (re-exported for tests)
from .elements.draw import draw_element
from .errors import ComposeError
from .geometry import px_to_pt, swap_for_angle
from .image_normalize import contain_fit_rect, insert_image_compatible
from .schema import ComposeManifest, FileSource, PageIn
from .signing import SigningConfig, SigningError, sign_pdf

# A page that ends up with a non-positive display size (missing/corrupt
# dimension data) falls back to A4 at 96 DPI rather than producing an invalid
# (or crashing) PDF page.
_A4_WIDTH_PX = 794
_A4_HEIGHT_PX = 1123

_FETCH_TIMEOUT_SECONDS = 30



@dataclass(frozen=True)
class ComposeOptions:
    """Limits and safety settings for one compose_document() call. Nothing is
    read from the environment.

    hard_timeout_seconds: a ThreadPoolExecutor future can't be cancelled once
        it starts running, so the only real way to stop a pathological job is
        for compose_document() to check its own elapsed time and bail.
        Otherwise a handful of oversized or hostile manifests could
        permanently occupy every worker thread.
    max_asset_bytes: cap on any single fetched HTTP response, rather than
        buffering it unbounded. 100 MB by default (not a smaller "just
        metadata" number): ElementIn.value can be an inline base64 data: URI
        for signature_image/file:image elements, so a legitimate manifest can
        carry real signature/photo-capture bytes directly.
    allowed_asset_hosts: exact lowercase hostnames files[].url and element
        image URLs may point at. Empty means unrestricted.
    """

    hard_timeout_seconds: float = 300.0
    max_asset_bytes: int = 100 * 1024 * 1024
    allowed_asset_hosts: frozenset[str] = field(default_factory=frozenset)


_logger = logging.getLogger(__name__)


class ComposeTimeoutError(ComposeError):
    """Raised when a single compose_document() call runs past
    ComposeOptions.hard_timeout_seconds — a ComposeError subclass so it's
    still caught anywhere that catches ComposeError, but a caller can check
    for this specific subclass first (e.g. to answer 504 instead of 422): the
    input wasn't necessarily invalid, the job just ran too long."""


class DisallowedUrlError(ComposeError):
    """Raised when the manifest references a URL outside
    ComposeOptions.allowed_asset_hosts."""


def _fetch_bytes_capped(
    client: httpx.Client, url: str, context: str, max_bytes: int
) -> bytes:
    """Streams the response instead of a plain client.get(...).content —
    httpx buffers the whole body internally regardless of when .content is
    accessed, so capping requires reading chunk-by-chunk and bailing the
    moment the running total crosses max_bytes, rather
    than ever holding a full oversized body in memory at all.

    No scheme/host check here — every url this function ever sees has
    already passed ComposeManifest.validate_asset_urls() against
    ComposeOptions.allowed_asset_hosts, which compose_document() runs before
    fetching anything."""
    try:
        with client.stream("GET", url, timeout=_FETCH_TIMEOUT_SECONDS) as response:
            response.raise_for_status()
            buf = bytearray()
            for chunk in response.iter_bytes():
                buf += chunk
                if len(buf) > max_bytes:
                    raise ComposeError(f"{context} exceeds {max_bytes} bytes")
            return bytes(buf)
    except httpx.HTTPError as exc:
        raise ComposeError(f"could not fetch {context}: {exc}") from exc


def _resolve_file_bytes(
    file_id: str,
    file_source: FileSource,
    client: httpx.Client | None,
    cache: dict[str, bytes],
    max_bytes: int,
) -> bytes:
    """Fetches one FileSource's presigned URL exactly once per
    compose_document() call, regardless of how many pages reference it —
    cached by file_id. In-memory `content` is returned as is."""
    if file_id in cache:
        return cache[file_id]
    if file_source.content is not None:
        cache[file_id] = file_source.content
        return cache[file_id]
    if client is None:
        raise ComposeError(f"source asset (file_id={file_id}) needs an HTTP client to fetch its url")

    cache[file_id] = _fetch_bytes_capped(
        client, file_source.url, f"source asset (file_id={file_id})", max_bytes
    )
    return cache[file_id]


def _fetch_element_asset(
    client: httpx.Client, url: str, cache: dict[str, bytes], max_bytes: int
) -> bytes:
    """Separate from _resolve_file_bytes()'s file_id-keyed cache — element-level
    image assets (elements.py's ResolveAsset callback) are only ever given as
    URLs, keyed by that URL directly."""
    if url in cache:
        return cache[url]
    cache[url] = _fetch_bytes_capped(client, url, "element asset", max_bytes)
    return cache[url]


def _display_size_px(page_in: PageIn) -> tuple[float, float, bool]:
    """Third element: whether the A4 fallback was applied — callers that
    place an image-as-page source need this, since the "page rect matches
    the image's own aspect ratio by construction" assumption (see
    image_normalize.py's contain_fit_rect docstring) only holds when the
    real page dimensions are used."""
    disp_w, disp_h = swap_for_angle(page_in.width_px, page_in.height_px, page_in.angle)
    if disp_w <= 0 or disp_h <= 0:
        return _A4_WIDTH_PX, _A4_HEIGHT_PX, True
    return disp_w, disp_h, False


def _resolve_pdf_doc(file_id: str, source_bytes: bytes, cache: dict[str, fitz.Document]) -> fitz.Document:
    """Caches the parsed fitz.Document per file_id, alongside the existing
    raw-bytes cache — a manifest with many pages referencing the same
    source file would otherwise re-parse it from scratch for every single page
    Caller (compose_document) closes every cached doc once,
    after the whole document is built."""
    if file_id in cache:
        return cache[file_id]
    try:
        doc = fitz.open(stream=source_bytes, filetype="pdf")
    except Exception as exc:  # malformed/corrupt source PDF
        raise ComposeError(f"could not open source PDF page: {exc}") from exc
    cache[file_id] = doc
    return doc


def _place_page_source(
    dest_page: fitz.Page,
    source_type: str,
    source_page_no: int,
    angle: int,
    source_bytes: bytes,
    src_doc: fitz.Document | None = None,
    is_a4_fallback: bool = False,
) -> None:
    if source_type == "pdf":
        if source_page_no < 1 or source_page_no > src_doc.page_count:
            raise ComposeError(
                f"source_page_no {source_page_no} out of range (1-{src_doc.page_count})"
            )
        src_page = src_doc[source_page_no - 1]
        if src_page.get_contents():  # older PyMuPDF raises on a blank source page
            dest_page.show_pdf_page(dest_page.rect, src_doc, source_page_no - 1, rotate=angle)
        _copy_link_annotations(dest_page, src_page, angle)
    else:  # image-as-page
        try:
            if is_a4_fallback:
                # The A4 fallback breaks the "page rect matches the image's
                # own aspect by construction" assumption keep_proportion=True
                # otherwise relies on here — contain-fit explicitly instead
                # of letting insert_image_compatible's default stretch a
                # non-A4-aspect image.
                fit_rect = contain_fit_rect(dest_page.rect, source_bytes)
                insert_image_compatible(
                    dest_page, fit_rect, source_bytes, rotate=angle, keep_proportion=False
                )
            else:
                insert_image_compatible(dest_page, dest_page.rect, source_bytes, rotate=angle)
        except Exception as exc:  # unrecognized/corrupt image bytes, even after normalization
            raise ComposeError(f"could not place image page: {exc}") from exc


def compose_document(
    manifest: ComposeManifest,
    http_client: httpx.Client | None = None,
    options: ComposeOptions | None = None,
    signing: SigningConfig | None = None,
) -> tuple[bytes, str | None, list[str]]:
    """Builds the destination PDF. Returns (pdf_bytes, sha256 hex or None,
    skipped element labels).

    `http_client` is only needed when the manifest references remote URLs;
    manifests built from in-memory `content` can omit it.

    `signing` is required when manifest.apply_digital_signature is true;
    asking for a signature without supplying a SigningConfig raises
    ComposeError.
    """
    options = options or ComposeOptions()
    if manifest.apply_digital_signature and signing is None:
        raise ComposeError("apply_digital_signature requested but no SigningConfig was supplied")
    try:
        manifest.validate_asset_urls(options.allowed_asset_hosts)
    except ValueError as exc:
        raise DisallowedUrlError(str(exc)) from exc

    dest_doc = fitz.open()
    file_bytes_cache: dict[str, bytes] = {}
    pdf_doc_cache: dict[str, fitz.Document] = {}
    element_asset_cache: dict[str, bytes] = {}
    skipped_elements: list[str] = []
    start = time.monotonic()

    def resolve_asset(url: str) -> bytes:
        # _fetch_element_asset raises ComposeError (via _fetch_bytes_capped)
        # on a failed/timed-out/oversized fetch. ComposeError's contract
        # (errors.py) is "always fail the whole request" — correct for
        # _resolve_file_bytes' page-source fetch below (nothing to build the
        # page on), but wrong here: a broken image/signature *element* asset
        # is exactly the kind of single-element failure that must be skipped,
        # not one that takes down an otherwise-good
        # document. Re-raised as a plain exception so the per-element loop's
        # `except Exception` skip-and-continue branch handles it instead of
        # the `except ComposeError: raise` branch reserved for text_render's
        # unrenderable-text case.
        if http_client is None:
            raise RuntimeError("element asset url needs an HTTP client to fetch")
        try:
            return _fetch_element_asset(
                http_client, url, element_asset_cache, options.max_asset_bytes
            )
        except ComposeError as exc:
            raise RuntimeError(str(exc)) from exc

    def _check_deadline() -> None:
        # Checked at both loop levels below, not just once per
        # page: a single page can carry up to 500 elements (schema.py),
        # each potentially waiting on its own up-to-_FETCH_TIMEOUT_SECONDS
        # asset fetch, so a per-page-only check could still let one
        # pathological page run far past the deadline before it's ever
        # re-examined. Raised outside the per-element try/except below (an
        # element failure is skip-and-continue; a timeout must always
        # propagate and fail the whole request, same as a page-source
        # failure).
        elapsed = time.monotonic() - start
        if elapsed > options.hard_timeout_seconds:
            raise ComposeTimeoutError(
                f"compose exceeded hard timeout of {options.hard_timeout_seconds}s"
            )

    try:
        for page_in in manifest.pages:
            _check_deadline()

            disp_w_px, disp_h_px, is_a4_fallback = _display_size_px(page_in)
            dest_page = dest_doc.new_page(
                width=px_to_pt(disp_w_px), height=px_to_pt(disp_h_px)
            )

            file_source = manifest.files[page_in.source_file_id]
            source_bytes = _resolve_file_bytes(
                page_in.source_file_id,
                file_source,
                http_client,
                file_bytes_cache,
                options.max_asset_bytes,
            )
            src_doc = None
            if file_source.type == "pdf":
                src_doc = _resolve_pdf_doc(page_in.source_file_id, source_bytes, pdf_doc_cache)
            # Page-source failures are NOT caught here — a corrupt/missing
            # source page means the whole page (and thus the whole document)
            # has nothing to build on, so this still raises ComposeError and
            # fails the entire request, unlike the per-element loop below.
            _place_page_source(
                dest_page,
                file_source.type,
                page_in.source_page_no,
                page_in.angle,
                source_bytes,
                src_doc=src_doc,
                is_a4_fallback=is_a4_fallback,
            )

            for element in page_in.elements:
                _check_deadline()

                # One bad element (malformed data URI, zero-height rect,
                # corrupt image bytes) must not take down an
                # otherwise-good document: skip just that element, log the
                # full traceback so nothing is silently lost, and keep
                # rendering the rest of the page. This is the one place in
                # this codebase that skips-and-continues rather than
                # wrap-and-raise or fall-back-to-default — deliberately
                # scoped to per-element failures only.
                try:
                    draw_element(dest_page, element, dest_page.rect.width, dest_page.rect.height, resolve_asset)
                except ComposeError:
                    # text_render.py raises ComposeError (not a
                    # plain exception) specifically for unrenderable text
                    # (e.g. a signer's name in a script this engine can't
                    # correctly render) so it is NOT silently skipped like
                    # an ordinary bad element — it must fail the whole
                    # request, same as a page-source failure or a timeout.
                    raise
                except Exception as exc:
                    _logger.exception(
                        "skipping undrawable element (type=%s, source_page_no=%s): %s",
                        element.type, page_in.source_page_no, exc,
                    )
                    skipped_elements.append(element.type)

        # Without this, the composed PDF has no /Info Title at all, and
        # Chrome's built-in PDF viewer (which prefers the PDF's own title
        # metadata, but falls back to the request URL's last path segment
        # when there isn't one) shows that URL fragment (often an opaque id)
        # instead of the document's real name, even when a Content-Disposition
        # header already carries the correct filename.
        if manifest.document_name:
            meta = dest_doc.metadata or {}
            meta["title"] = manifest.document_name
            dest_doc.set_metadata(meta)

        pdf_bytes = dest_doc.tobytes(garbage=4, deflate=True)
    finally:
        dest_doc.close()
        for cached_doc in pdf_doc_cache.values():
            cached_doc.close()

    if manifest.apply_digital_signature:
        try:
            pdf_bytes = sign_pdf(pdf_bytes, signing)
        except SigningError as exc:
            raise ComposeError(f"digital signature failed: {exc}") from exc

    # Hashed AFTER signing (when requested) — result_hash must reflect the
    # exact bytes actually stored/sent, not a pre-signature intermediate.
    result_hash = hashlib.sha256(pdf_bytes).hexdigest() if manifest.want_hash else None
    return pdf_bytes, result_hash, skipped_elements
