# Implementation tracker

Legend: `[ ]` todo, `[~]` in progress, `[x]` done.

## Phase 0: naming and setup
- [x] Choose final package name: **`pdfcompose`** (PyPI free as of 2026-12-06; GitHub has unrelated 0-star repos with similar names)
- [x] Decide GitHub org/user and repo names (library and service); the repos are created by the maintainer, local work first
- [x] `.gitignore` covers environment files, keys and certificates, caches and build output

## Phase 1: documentation
- [x] `00-overview.md`
- [x] `implementation-tracker.md`
- [x] `microservice-plan.md`

## Phase 2: cleanup
- [x] Neutral comments, names and strings in every module
- [x] Remove the page-screenshot route and its browser dependency
- [x] Remove element types that only made sense for one product (the `category` taxonomy is redesigned in Phase 5)
- [x] Forbidden-terms gate (`scripts/check_forbidden_terms.sh`, term list kept outside the repo) returns nothing
- [x] Add the gate to CI (Phase 6)

## Phase 3: package structure
- [x] `pyproject.toml` (hatchling, Python >= 3.10, extras `sign`, `detect`, `dev`; no `service` extra because the service is its own repo)
- [x] Move code to `src/pdfcompose/` (library only: no HTTP app, callbacks or tokens; service code lives in the separate service repo)
- [x] Replace import-time env config with constructor arguments (`ComposeOptions`, `SigningConfig`, `ComposeManifest.validate_asset_urls`)
- [x] Bundle fonts with licenses; load through `importlib.resources` (all four families are OFL 1.1, 7.8 MB, wheel 4 MB)
- [x] `register_font()` (and `list_fonts()`, pulled forward from Phase 5)

## Phase 4: new features
- [x] `PdfNormalizer` (unlock with password, repair, strip JS/embedded files, flatten rotation, default output) in `normalize.py`
- [x] `PdfMerger` (PDFs + images, page selection, order, EXIF rotation, page sizes) in `merge.py`
- [x] `PdfRasterizer` (render pages, page sizes, pixel cap) in `rasterize.py`
- [x] `PdfComposer` fluent builder with signed and unsigned output in `builder.py` 
- [x] `SigningConfig` + `generate_self_signed_cert()` (old `scripts/gen_dev_signing_cert.py` deleted)

## Phase 5: elements and fonts
- [x] Element registry, `list_elements()` (`elements/registry.py`; 10 types with aliases; unknown types rejected at parse time; `category` derived, no longer supplied by the caller)
- [x] `Position` model with `pt`/`px`/`pct` (per-field units, e.g. `x="60%", width="180px"`) in `position.py`
- [x] `list_fonts()` (done in Phase 3)
- [x] Documented table of elements, fields and fonts (`docs/elements-and-fonts.md`, generated from the code; a test fails if it drifts)

## Phase 6: tests and CI
- [x] Port the existing tests (library tests ported; service tests were ported to the service repo)
- [x] New tests: normalize (encrypted, corrupt, repair, JS, rotation), merge (pdf+image, page selection), rasterize, signing (signed vs unsigned), fonts, registry, position, composer builder (340 pass on PyMuPDF 1.24.10 and 2.2, Python 3.10 to 3.12)
- [x] GitHub Actions `.github/workflows/ci.yml`: ruff, pytest matrix (3.10 to 3.12), build + `twine check` + wheel contents (`scripts/check_wheel.py`) + tests against the installed wheel, forbidden-terms gate (`FORBIDDEN_TERMS` repo variable; skips with a notice when unset)
- [x] Examples run end to end in CI (`tests/test_readme_examples.py` executes every README example)
- [ ] After the repo exists: set the `FORBIDDEN_TERMS` repository variable (Settings > Secrets and variables > Actions > Variables)

## Phase 7: public docs
- [x] README (lead, what it is and is not, quickstart per feature, AGPL note, "not affiliated" notice)
- [x] `docs/` guides: composing, signing, security, field detection, index; every runnable Python block is executed by `tests/test_readme_examples.py`
- [x] `LICENSE` (AGPL-3.0, verbatim from PyMuPDF's license file, 661 lines), `NOTICE` (font and dependency attributions), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`
- [x] Issue forms (bug, feature), PR template; sdist and wheel carry LICENSE and NOTICE
- [x] Moved to Phase 8 (needs the repo name): `[project.urls]`, absolute links in the README for PyPI, CI badge

## Phase 8: git and publish
- [x] `.gitignore`: environment files, keys and certificates, caches, build output, virtualenvs
- [x] Pre-commit review: forbidden-terms gate (also scanning `docs/plan/`), file list review (96 files), secret scan, local `.env`/`.envrc` values checked against every committed file
- [x] `git init`, first commit, tag `v0.1.0` 
- [x] **Ask the maintainer before** creating the GitHub repo and pushing
- [x] `[project.urls]`, absolute links in the README for PyPI, CI badge (needs the repo name)
- [ ] Topics, labels, good-first-issues
- [ ] Enable private vulnerability reporting (SECURITY.md relies on it); set the `FORBIDDEN_TERMS` Actions variable
- [ ] Decide PyPI publishing; until then the README installs from a checkout

## Phase 9: microservice repo (see microservice-plan.md)
- [x] Scaffold repo `pdfcompose-service` (src layout, depends on `pdfcompose[sign]>=0.1.0,<0.2`); the parked drafts were removed from this repo
- [x] Endpoints (`/rasterize`, `/page-dimensions`, `/normalize`, `/merge`, `/compose`, `/detect`, `/health`) and HMAC auth, checked before body parsing
- [x] Dockerfile (`runtime` and `ml` targets) and compose file; runtime image built and run (non-root, read-only filesystem, 561 MB); `ml` target not built
- [x] Client snippets: curl, Python, Node, PHP verified against a live server; Go written but not run (no Go toolchain here)
- [x] Tests (72) and CI (lint, pytest 3.10 to 3.12, docker build and start, forbidden-terms gate)
- [ ] Set the `PDFCOMPOSE_SPEC` Actions variable (a git URL at the release tag) until the library is on a package index; set `FORBIDDEN_TERMS`; enable private vulnerability reporting
- [x] Add the repo name to links (README, Dockerfile example) once it is chosen

## Before the first push
- [x] PyMuPDF 2.x dependencies checked, no version limit needed: `pymupdf_layout` 2.x is an empty placeholder and the layout code ships inside PyMuPDF (AGPL)
- [x] Fixed: normalizing a blank rotated page, or composing onto a blank page, failed on PyMuPDF 1.24.10
- [x] Field detection labeled experimental
- [ ] Field detection: map detections to suggested elements with a `Position`, and add tests
- [x] README section and keywords for the DocuSign-alternative positioning
- [x] License confirmed by the maintainer: AGPL-3.0
- [x] README redesign, getting-started guide, files guide, help page and a runnable example
- [x] Publish workflow (`.github/workflows/publish.yml`): a published GitHub release goes to PyPI through trusted publishing
- [x] Version 0.1.1 prepared for PyPI, with `pip install pdfcompose` in the docs
- [ ] Publish the `v0.1.1` GitHub release (uploads to PyPI), then point `pdfcompose-service` at the PyPI package
