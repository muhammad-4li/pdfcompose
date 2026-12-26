# Contributing

Thanks for helping. Bug reports, fixes, tests and documentation improvements are all welcome.

## Set up

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest                      # the whole suite takes a few seconds
ruff check src tests examples
```

Python 3.10 to 3.12 are supported, and CI runs all three. The suite also passes on PyMuPDF 1.24.10 and on the
current 2.x release; if you change PyMuPDF-facing code, try both.

## Making a change

1. Open an issue first for anything larger than a small fix, so we can agree on the shape before you write it.
2. Add or update tests. Bugs get a test that fails without the fix.
3. Keep the code and docs plain: short functions, clear names, comments that say *why*.
4. Run `pytest` and `ruff check src tests examples` before you open the pull request.

Things that have a test guarding them:

- Every Python example in `README.md`, `docs/getting-started.md` and the files, composing and signing guides is
  executed, and so is `examples/service_agreement.py`. If you
  change an API, update the docs in the same change. Mark an example that cannot run as <code>```python notest</code>.
- `docs/elements-and-fonts.md` is generated from the element registry. After changing the registry, regenerate it:

  ```bash
  python -c "from pdfcompose.elements import reference_markdown; print(reference_markdown(), end='')" > docs/elements-and-fonts.md
  ```

## Adding an element type

Register it in `src/pdfcompose/elements/registry.py` (type name, aliases, the fields it reads, and whether it fetches
a URL), draw it in `elements/draw.py`, add tests, and regenerate the reference document as above.

## Security

Report vulnerabilities privately; see [SECURITY.md](SECURITY.md). Never put certificates, keys or real documents in an
issue or a test fixture. Generate fixtures in the test.

## License of contributions

`pdfcompose` is AGPL-3.0-only. By submitting a contribution you agree to license it under the same terms. You keep
your copyright.

## Conduct

Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
