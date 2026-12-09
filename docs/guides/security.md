# Handling untrusted input

PDFs and images from users are untrusted. This page lists what `pdfcompose` does about it and what stays your
responsibility. To report a vulnerability, see [SECURITY.md](../../SECURITY.md).

## What the library does

| Risk | Defence |
|---|---|
| JavaScript, launch actions and attachments inside a PDF | `PdfNormalizer` removes them (it runs by default in `PdfComposer`). Each can be turned off with a constructor flag. |
| Encrypted or damaged files | Normalization unlocks with the password you give and repairs what it can. Failures raise `PdfPasswordRequired`, `PdfWrongPassword` or `PdfCorruptError`. |
| Page rotation tricks | Rotation is flattened so every page has rotation 0 and coordinates mean the same thing everywhere. |
| Huge renders | `PdfRasterizer(max_pixels=...)` refuses a page or dpi that would exceed the pixel cap (default 100 million) with `PdfLimitError`. |
| Server-side request forgery through manifest URLs | `ComposeOptions(allowed_asset_hosts=frozenset({"files.example.com"}))` restricts every URL the manifest asks the engine to fetch (`files[].url` and image URLs) to http(s) on exactly those hosts. A manifest that breaks the rule raises `DisallowedUrlError` before anything is fetched. |
| Unbounded downloads | `max_asset_bytes` (default 100 MB) caps any single fetched response. |
| Runaway jobs | `hard_timeout_seconds` (default 300) makes `compose_document()` stop and raise `ComposeTimeoutError`. |
| Oversized manifests | At most 500 pages per manifest and 500 elements per page. |

## What stays with you

- **The allowlist is empty by default, which means unrestricted.** If manifests come from anyone you do not control,
  set `allowed_asset_hosts`. Matching is by exact hostname; wildcards are deliberately unsupported.
  `ComposeManifest.validate_asset_urls(hosts)` lets you reject a bad request earlier, while parsing it.
- **Run it with the resource limits your platform gives you** (memory, CPU, wall time). PDF parsing is complex, and a
  hostile file can be slow or large even when it is handled correctly.
- **Embedded images and fonts are decoded by native libraries** (PyMuPDF, Pillow). Keep them updated.
- **Signing keys.** Keep certificates and passphrases out of source control, and give the library only the ones the
  process needs.
- **Licensing.** PyMuPDF is AGPL-3.0, so `pdfcompose` is too. If you offer it as a network service, AGPL section 13
  applies to you. The README explains the practical options.
