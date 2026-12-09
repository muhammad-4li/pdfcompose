# Overview

## Goal

Two public deliverables:

1. **Library** (Python, pip-installable): PDF normalize/unlock, merge (PDF + images), rasterize, element
   placement/composition, fonts, and optional PAdES digital signing.
2. **Microservice** (separate repo): an HTTP wrapper around the library, authenticated with HMAC tokens, for
   callers written in any language.

## Feature list

| # | Feature | Module |
|---|---------|--------|
| 1 | PDF page to image | `rasterize.py` |
| 2 | Password-protected PDF to normal PDF | `normalize.py` |
| 3 | Any PDF to a normalized/default PDF | `normalize.py` |
| 4 | Merge multiple PDFs | `merge.py` |
| 5 | Merge PDFs + images into one PDF | `merge.py` |
| 6 | Place elements on pages, with a normalized structure | `composer.py`, `schema.py` |
| 7 | List of supported elements | `elements/registry.py` (`list_elements()`) |
| 8 | Supported fonts and a font list | `fonts/` (`list_fonts()`, bundled TTFs) |
| 9 | Build signed (PAdES) and unsigned PDFs | `signing.py`, `composer.py` |
| opt | Form-field detection (ML) | `detect/` behind the `[detect]` extra |

Out of scope: rendering web pages to PDF or images (a large server-side request surface).

## Decisions

- **Auth lives only in the service repo.** The library has no tokens or HMAC; it is plain Python functions and
  classes. HMAC auth and its configuration belong to the microservice repo (see `microservice-plan.md`).
- **License: AGPL-3.0.** PyMuPDF is AGPL-3.0 (or commercial from Artifex), so anything importing it is
  effectively AGPL. Library and service are both AGPL-3.0. People who call the HTTP service from
  another program are not affected. A permissive rewrite (pypdfium2, pikepdf, reportlab) is a possible
  later project, not part of v0.1.
- **Language:** Python >= 3.10.
- **Name:** `pdfcompose`. It must not contain "docusign" or any other trademark.
- **Layout:** src layout, `pyproject.toml`, hatchling. Extras: `[sign]`, `[detect]`, `[dev]`.
- **Config via constructor arguments**, not environment variables read at import time.
- **Fonts are bundled** in the wheel (Arimo, Tinos, Cousine, Carlito; all four are SIL OFL 1.1, as embedded in the
  font files and the upstream package copyright) so it works without system fonts. License texts live in
  `src/pdfcompose/fonts/data/LICENSE-*.txt`.

## SEO and positioning

README leads with: open-source PDF composition, merge and PAdES e-signature library, a self-hostable
alternative to the PDF and signing core of DocuSign-style products. Use "DocuSign" nominatively only,
add a "not affiliated" notice, and state honestly what the package is not (no signing workflow,
identity verification or audit trail; self-signed certificates show as "unverified" in Acrobat).

## Order of work

See `implementation-tracker.md`. A forbidden-terms check (`scripts/check_forbidden_terms.sh`, term list kept
outside the repository) runs before each release and in CI, so unwanted names never reach the history.
