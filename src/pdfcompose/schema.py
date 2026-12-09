"""
Pydantic models for a compose request — the "compose manifest".
The caller must resolve every visibility, read-only-fallback and border-fallback
question before building this manifest, so this engine only ever sees one flat,
already-decided element list per page with no per-recipient or fallback
concepts to interpret.
"""
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from . import fonts
from .elements.registry import ElementSpec, get_element
from .position import Position


def _coerce_null_scalar(v, default):
    """Shared mode="before" coercion: null -> the field's own default, so a
    recipient leaving a field blank (stored as `null`) doesn't reject the
    WHOLE manifest under strict-type validation. Same class of problem as
    cell_data/col_headers below, generalized."""
    return default if v is None else v


def validate_outbound_url(url: str, allowed_hosts: "set[str] | frozenset[str]", context: str) -> None:
    """Raises ValueError unless `url` is http(s) with a host in `allowed_hosts`.

    An empty allowlist means unrestricted: nothing is checked. Hosts are exact
    hostnames (lowercase); wildcard subdomain matching is deliberately not
    supported.
    """
    if not allowed_hosts:
        return
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"{context} must be http(s): {url!r}")
    # .hostname is already lowercased and strips both the port and any
    # userinfo (`http://good.host@evil.host/`.hostname == "evil.host", not
    # "good.host") - no extra parsing/sanitization needed here.
    if parsed.hostname is None or parsed.hostname not in allowed_hosts:
        raise ValueError(f"{context} host not in allowlist: {parsed.hostname!r}")


def _check_font_family(v: str) -> str:
    """Accepts exactly the families in fonts.FONT_REGISTRY (bundled ones plus
    anything added with fonts.register_font)."""
    family = v.strip().lower() if isinstance(v, str) else v
    if family not in fonts.FONT_REGISTRY:
        raise ValueError(f"unknown font_family {v!r}; available: {fonts.list_fonts()}")
    return family


class TableConfig(BaseModel):
    """The one-sided-border algorithm in table_render.py depends on exactly
    these resolved fields; the caller must apply any border fallback before
    building the manifest, so this engine never has to."""

    has_header: bool = False
    row_height_px: float = 35
    auto_col_width: bool = False
    col_headers: list[str] = Field(default_factory=list)
    col_widths_px: list[float] = Field(default_factory=list)
    cell_data: list[list[str]] = Field(default_factory=list)

    # A table with unfilled cells/headers (or no data rows at all — header-
    # only) must still compose successfully, not 422 the entire request.
    # A blank cell is commonly serialized as `null`, and strict
    # `list[list[str]]` validation would reject the WHOLE manifest (every
    # page, every element) over that single null — before table_render.py's
    # handling of empty/short rows ever got a chance to run. Coerce rather
    # than reject: missing/null -> "", so whatever data IS present still
    # renders.
    @field_validator("cell_data", mode="before")
    @classmethod
    def _coerce_cell_data(cls, v):
        if not v:
            return []
        return [
            ["" if cell is None else str(cell) for cell in row] if isinstance(row, list) else []
            for row in v
        ]

    @field_validator("col_headers", mode="before")
    @classmethod
    def _coerce_col_headers(cls, v):
        if not v:
            return []
        return ["" if h is None else str(h) for h in v]

    # Mirrors table_render.py's own `w or 100` fallback for a falsy width —
    # a null/non-numeric width becomes 0 here so that existing fallback (not
    # a second one) is what actually applies.
    @field_validator("col_widths_px", mode="before")
    @classmethod
    def _coerce_col_widths(cls, v):
        if not v:
            return []
        return [w if isinstance(w, (int, float)) and not isinstance(w, bool) else 0 for w in v]

    header_bg_color: str = "#f2f2f2"
    font_color: str = "#000000"
    font_size: float = 13
    font_style: list[str] = Field(default_factory=list)

    @field_validator("font_color", mode="before")
    @classmethod
    def _coerce_font_color(cls, v):
        return _coerce_null_scalar(v, "#000000")

    @field_validator("font_size", mode="before")
    @classmethod
    def _coerce_font_size(cls, v):
        return _coerce_null_scalar(v, 13)

    # The caller must supply this already resolved (element override, else
    # document default, else fallback) — see fonts.py's FONT_REGISTRY and
    # ElementIn.font_family below for the full rationale.
    # An unrecognized family is rejected at manifest-parse time, before any
    # drawing code runs.
    font_family: str = fonts.DEFAULT_FONT_FAMILY

    @field_validator("font_family")
    @classmethod
    def _validate_font_family(cls, v):
        return _check_font_family(v)

    border_outer_style: str = "solid"
    border_outer_width_px: float = 1
    border_outer_color: str = "#dee2e6"
    border_row_style: str = "solid"
    border_row_width_px: float = 1
    border_row_color: str = "#dee2e6"
    border_col_style: str = "solid"
    border_col_width_px: float = 1
    border_col_color: str = "#dee2e6"


class ElementIn(BaseModel):
    """One thing to draw on a page. `type` picks what (see
    pdfcompose.elements.list_elements()); the other fields are read by the
    types that use them (the registry lists which)."""

    type: str
    position: Position

    @field_validator("type", mode="before")
    @classmethod
    def _resolve_type(cls, v):
        # Aliases resolve to their canonical type; unknown types are rejected
        # here, at parse time, with the list of supported ones.
        return get_element(v).type

    @property
    def spec(self) -> ElementSpec:
        return get_element(self.type)

    @property
    def category(self) -> str:
        return self.spec.category

    font_color: str = "#000000"
    font_size: float = 13
    font_style: list[str] = Field(default_factory=list)

    @field_validator("font_color", mode="before")
    @classmethod
    def _coerce_font_color(cls, v):
        return _coerce_null_scalar(v, "#000000")

    @field_validator("font_size", mode="before")
    @classmethod
    def _coerce_font_size(cls, v):
        return _coerce_null_scalar(v, 13)

    # Validated against the font registry so an unrecognized value is
    # rejected at parse time, not as a runtime KeyError deep in fonts.
    font_family: str = fonts.DEFAULT_FONT_FAMILY

    @field_validator("font_family")
    @classmethod
    def _validate_font_family(cls, v):
        return _check_font_family(v)

    # Fill/background color for badge, attachment and line; None uses the
    # type's own default.
    fill_color: str | None = None

    # Only meaningful for type == "line": rotation around the box center, degrees.
    angle: float = 0

    label: str | None = None

    # The already-resolved value; its shape depends on `type`:
    #   text/note                 -> str
    #   choice                    -> str, or list[str] for several selections
    #   checkbox / badge          -> bool
    #   signature / image         -> str, a base64 data URI ("data:image/png;base64,...")
    #                                or an http(s) URL the engine downloads
    #   attachment                -> unused (the label is drawn)
    #   table                     -> None (see `table` instead)
    value: str | list[str] | bool | None = None

    # attachment: URL the box links to. None means no link, just the label.
    download_url: str | None = None

    # table
    table: TableConfig | None = None


class FileSource(BaseModel):
    """One source PDF/image, described exactly once per manifest regardless of
    how many pages it contributes — see ComposeManifest.files.

    Give exactly one of:
      - `url`: a directly fetchable URL (typically a presigned URL on
        S3-compatible object storage) reachable from the engine, never a route
        that calls back into the host application. One mechanism is used for
        every remote file regardless of size.
      - `content`: the file bytes, for in-process use (the PdfComposer builder
        uses this). It is never serialized.
    """

    type: Literal["pdf", "image"]
    url: str | None = None
    content: bytes | None = Field(default=None, exclude=True, repr=False)

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "FileSource":
        if (self.url is None) == (self.content is None):
            raise ValueError("a file source needs exactly one of `url` or `content`")
        return self


class PageIn(BaseModel):
    source_file_id: str  # key into ComposeManifest.files
    source_page_no: int = 1
    angle: Literal[0, 90, 180, 270] = 0
    width_px: float
    height_px: float
    # Capped so a single page can't carry an unbounded element
    # count — a pathological/hostile manifest would otherwise tie up a
    # compose_document() call (and its executor thread) indefinitely.
    elements: list[ElementIn] = Field(default_factory=list, max_length=500)


class ComposeManifest(BaseModel):
    document_id: str
    # The document's own display name — set as the composed PDF's /Info
    # Title so PDF viewers (Chrome's built-in viewer in particular) show it
    # instead of falling back to the request URL's last path segment when the
    # PDF carries no title metadata of its own.
    document_name: str | None = None
    files: dict[str, FileSource] = Field(default_factory=dict)
    # Capped for the same reason as PageIn.elements above.
    pages: list[PageIn] = Field(max_length=500)

    want_hash: bool = True

    # When true, the composed PDF is run through signing.py's pyHanko-based
    # PAdES signer before hashing — see signing.py's module docstring. Callers
    # should set this only for the final compose call, never for a live
    # preview — signing the same document repeatedly on every preview request
    # would be wasted work with no benefit.
    apply_digital_signature: bool = False

    @model_validator(mode="after")
    def _pages_reference_known_files(self) -> "ComposeManifest":
        missing = {p.source_file_id for p in self.pages} - set(self.files)
        if missing:
            raise ValueError(f"pages reference unknown source_file_id(s): {sorted(missing)}")
        return self

    def validate_asset_urls(self, allowed_hosts: "set[str] | frozenset[str]") -> None:
        """Raises ValueError if any URL this manifest asks the engine to fetch
        (files[].url, and URL-valued image/signature element values) is not
        http(s) on an allowed host. An empty set means unrestricted.

        SSRF protection: these are caller-supplied URLs the engine will GET.
        compose_document() runs this check up front using
        ComposeOptions.allowed_asset_hosts; a service can also call it while
        parsing a request to reject bad input early.
        """
        for file_source in self.files.values():
            if file_source.url is not None:
                validate_outbound_url(file_source.url, allowed_hosts, "files[].url")
        for page in self.pages:
            for element in page.elements:
                # signature and image values may be either a
                # data: URI (nothing to fetch, nothing to validate) or an
                # HTTP(S) URL the engine will GET. an attachment's
                # download_url is deliberately NOT validated: the engine only
                # writes it as a PDF link-annotation URI, so only the
                # eventual PDF viewer ever requests it.
                if (
                    element.spec.fetches_url
                    and isinstance(element.value, str)
                    and element.value
                    and not element.value.startswith("data:")
                ):
                    validate_outbound_url(element.value, allowed_hosts, "element image value")
