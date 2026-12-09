# service-staging

Parked service code that is **not part of the `pdfcompose` library** and is not yet adapted to it.
It becomes the separate microservice repo in Phase 9 (see `docs/plan/microservice-plan.md`).

Contents: `app/main.py` (FastAPI app, HMAC `X-Internal-Token` auth, body-size middleware, sync-or-202
compose), `app/callback.py`, their tests, `Dockerfile`, `requirements-*.txt`, `.env.example`.

Not yet done here (Phase 9):
- Imports still say `from .manifest ...` / `from .pdf_compose ...`; they must move to `pdfcompose.schema` /
  `pdfcompose.composer`.
- `callback_url` / `callback_token` were removed from the library schema; the service needs its own request
  model (subclass of `ComposeManifest`) and its allowlist for callback hosts.
- Env config (`ALLOWED_ASSET_HOSTS`, `SIGNING_CERT_*`, `MAX_ASSET_BYTES`, `COMPOSE_HARD_TIMEOUT_SECONDS`) is read
  here and passed to the library as `ComposeOptions` / `SigningConfig`.
- Parse-time 422 for disallowed URLs: call `ComposeManifest.validate_asset_urls(hosts)` while parsing.
- Dockerfile: install the library by git tag; fonts now ship inside the wheel, so the `fonts-croscore` /
  `fonts-crosextra-carlito` apt packages are no longer needed.
