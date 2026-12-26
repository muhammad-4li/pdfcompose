# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project follows [Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-12-26

First release on PyPI: `pip install pdfcompose`. The library code is the same as in 0.1.0.

## [0.1.0] - 2026-12-26

First public release.

### Added
- `PdfNormalizer`: unlock encrypted PDFs, repair damaged files, remove JavaScript, launch actions and embedded files,
  flatten page rotation (links follow the rotated page).
- `PdfMerger`: merge PDFs and images with page selection and ordering; fixed or fit-to-image page sizes, margins,
  EXIF orientation.
- `PdfRasterizer`: render pages to PNG or JPEG by dpi or width, with a pixel cap, and read page sizes without
  rendering.
- `PdfComposer` and `compose_document`: place elements on pages from a builder or a declarative manifest.
- Ten element types (text, note, checkbox, choice, signature, image, attachment, table, line, badge) with aliases,
  a registry (`list_elements`, `get_element`) and a generated reference document.
- `Position` with points, pixels and percent units.
- Bundled fonts: Arimo, Tinos, Cousine, Carlito (SIL OFL 1.1); `register_font` for your own.
- Optional PAdES-B signing and certificate generation (`pdfcompose[sign]`).
- Experimental: optional ML form-field detection (`pdfcompose[detect]`).
- Safety limits: asset-host allowlist (`allowed_asset_hosts`), `max_asset_bytes`, `hard_timeout_seconds`,
  rasterizer pixel cap.
