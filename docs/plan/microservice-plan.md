# Microservice plan (second repo)

A thin HTTP wrapper over the library so callers in any language can use it. It is meant to run on a
private network, behind HMAC-authenticated calls, and must not be exposed publicly.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness (no auth) |
| POST | `/rasterize` | PDF page to PNG/JPEG |
| POST | `/page-dimensions` | page sizes without rendering |
| POST | `/normalize` | unlock/repair/flatten, returns a normal PDF |
| POST | `/merge` | PDFs + images to one PDF |
| POST | `/compose` | element placement, optional digital signature |
| POST | `/detect` | optional, only in the ML image |

## Auth: HMAC token

Header `X-Internal-Token: {timestamp}.{nonce}.{signature}`, where
`signature = hex(HMAC_SHA256(secret, "{timestamp}.{nonce}"))`.

- Reject if more than 60 s skew (configurable).
- Compare with `hmac.compare_digest`.
- If the secret is not configured, fail closed with 503. An explicit `ALLOW_INSECURE_NO_TOKEN=1` is
  allowed for local development only.
- Route-level dependency so auth runs before body validation.

## Design notes

- Body-size middleware, worker executors, sync-or-202 compose logic, token check (draft in `service-staging/app/main.py`).
- Async result delivery with bounded retry (draft in `service-staging/app/callback.py`).
- Host allowlists for asset and callback URLs, as settings (env at app startup, passed to the library).

## Deployment

- Dockerfile: slim Python 3.11, library installed from a git tag. No Chromium. ML dependencies in a
  separate build target or image tag.
- `docker-compose.yaml` for local use, with an `.env.example` of neutral placeholders.
- Documentation includes token-signing snippets for PHP, Node, Python, Go and curl.

## Tests

Move `test_main`, `test_compose_endpoint`, `test_callback` here; add tests for `/normalize` and `/merge`,
and for bad, expired and missing tokens.

## License

AGPL-3.0, like the library.
