"""SSRF allowlist validation: ComposeManifest.validate_asset_urls() takes the
allowed hosts as an argument (the library reads no environment variables)."""
import pytest

from pdfcompose.position import Position
from pdfcompose.schema import ComposeManifest, ElementIn, FileSource, PageIn, TableConfig


def _manifest_with_file(url: str, **overrides) -> dict:
    kwargs = dict(
        document_id="doc1",
        files={"f1": FileSource(type="pdf", url=url)},
        pages=[PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[])],
        want_hash=False,
    )
    kwargs.update(overrides)
    return kwargs


def test_empty_allowlist_permits_any_host():
    hosts = set()

    manifest = ComposeManifest(**_manifest_with_file("http://169.254.169.254/latest/meta-data/"))
    manifest.validate_asset_urls(hosts)  # must not raise


def test_asset_host_not_in_allowlist_is_rejected():
    hosts = {"good.example"}

    with pytest.raises(ValueError, match="not in allowlist"):
        ComposeManifest(**_manifest_with_file("https://evil.example/asset.pdf")).validate_asset_urls(hosts)


def test_asset_host_in_allowlist_is_accepted():
    hosts = {"good.example"}

    manifest = ComposeManifest(**_manifest_with_file("https://good.example/asset.pdf"))
    manifest.validate_asset_urls(hosts)  # must not raise


@pytest.mark.parametrize("url", ["file:///etc/passwd", "gopher://evil.example/", "ftp://evil.example/"])
def test_non_http_scheme_is_rejected_even_with_matching_host(url):
    hosts = {"evil.example", "passwd"}

    with pytest.raises(ValueError, match="must be http"):
        ComposeManifest(**_manifest_with_file(url)).validate_asset_urls(hosts)


def test_userinfo_trick_is_not_bypassed():
    # http://good.host@evil.host/ — urlparse().hostname is "evil.host", not
    # "good.host"; confirms the allowlist checks the real host, not whatever
    # a caller puts before an '@'.
    hosts = {"good.host"}

    with pytest.raises(ValueError, match="not in allowlist"):
        ComposeManifest(**_manifest_with_file("http://good.host@evil.host/asset.pdf")).validate_asset_urls(hosts)


def test_data_uri_element_image_value_is_never_validated():
    hosts = {"good.example"}

    element = ElementIn(
        type="signature", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="data:image/png;base64,aGVsbG8=",
    )
    kwargs = _manifest_with_file("https://good.example/source.pdf")
    kwargs["pages"] = [PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[element])]
    ComposeManifest(**kwargs).validate_asset_urls(hosts)  # must not raise — data: URIs are never fetched


def test_url_valued_signature_image_is_validated():
    hosts = {"good.example"}

    element = ElementIn(
        type="signature", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="https://evil.example/sig.png",
    )
    kwargs = _manifest_with_file("https://good.example/source.pdf")
    kwargs["pages"] = [PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[element])]

    with pytest.raises(ValueError, match="not in allowlist"):
        ComposeManifest(**kwargs).validate_asset_urls(hosts)


def test_url_valued_file_image_is_validated():
    hosts = {"good.example"}

    element = ElementIn(
        type="image", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="https://evil.example/photo.png",
    )
    kwargs = _manifest_with_file("https://good.example/source.pdf")
    kwargs["pages"] = [PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[element])]

    with pytest.raises(ValueError, match="not in allowlist"):
        ComposeManifest(**kwargs).validate_asset_urls(hosts)


def test_empty_string_image_value_is_never_validated():
    # A legitimately absent image ("" — not a data: URI, not an http(s) URL)
    # must not be sent through validate_outbound_url once an allowlist is
    # configured; elements.py's _draw_image_value already treats "" as a
    # harmless no-op, so validation must match.
    hosts = {"good.example"}

    element = ElementIn(
        type="signature", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="",
    )
    kwargs = _manifest_with_file("https://good.example/source.pdf")
    kwargs["pages"] = [PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[element])]
    ComposeManifest(**kwargs).validate_asset_urls(hosts)  # must not raise


def test_attachment_download_url_is_never_validated():
    # download_url is only ever written as a PDF link-annotation URI
    # (elements.py's _draw_attachment) — this service never fetches it, so
    # it's explicitly out of scope for the allowlist.
    hosts = {"good.example"}

    element = ElementIn(
        type="attachment", position=Position(x="0%", y="0%", width="150px", height="20px"),
        value="report.pdf", label="report.pdf", download_url="https://evil.example/report.pdf",
    )
    kwargs = _manifest_with_file("https://good.example/source.pdf")
    kwargs["pages"] = [PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[element])]
    ComposeManifest(**kwargs).validate_asset_urls(hosts)  # must not raise


# null in a scalar field (e.g. a blank value) must coerce to that field's own
# default, not reject the whole manifest, same as the cell_data/col_headers
# coercion above.
@pytest.mark.parametrize("field,default", [("font_color", "#000000"), ("font_size", 13)])
def test_element_in_null_scalar_coerces_to_default(field, default):
    element = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="hi", **{field: None},
    )
    assert getattr(element, field) == default


@pytest.mark.parametrize("field", ["x", "y", "width", "height"])
def test_position_null_values_coerce_to_zero(field):
    kwargs = dict(x="10%", y="10%", width="50px", height="20px")
    kwargs[field] = None

    position = Position(**kwargs)

    assert getattr(position, field) is None  # kept as given...
    resolved = dict(zip(("x", "y", "width", "height"), position.resolve(600, 800), strict=True))
    assert resolved[field] == 0  # ...but resolves to 0


@pytest.mark.parametrize("field,default", [("font_color", "#000000"), ("font_size", 13)])
def test_table_config_null_scalar_coerces_to_default(field, default):
    table = TableConfig(**{field: None})
    assert getattr(table, field) == default
