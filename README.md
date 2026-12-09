# pdfcompose

**Open-source PDF composition, merge and e-signature library for Python.** Unlock and clean up uploaded PDFs, merge
PDFs and images into one document, place text, tables, images, checkboxes and signatures on any page, render pages to
PNG or JPEG, and seal the result with a PAdES digital signature. It is a self-hostable building block for the PDF and
signing core of document-signing products.

- **Normalize**: decrypt with a password, repair damaged files, strip JavaScript, launch actions and attachments,
  flatten page rotation.
- **Merge**: PDFs and images (JPEG, PNG, WebP, GIF, BMP, TIFF) with page selection and ordering; links survive.
- **Compose**: ten element types placed by points, pixels or percent, with bundled fonts that need no system install.
- **Sign**: PAdES-B signatures through [pyHanko](https://github.com/MatthiasValvekens/pyHanko) (optional extra).
- **Rasterize**: page to PNG or JPEG at a dpi or width, with a pixel cap.
- **Detect** (optional): find where form fields belong on a flat page with an ML model.
- **No configuration by environment.** Nothing is read from environment variables; you pass everything in.

**What it is not.** It does not run a signing workflow, check anyone's identity or keep an audit trail. A
self-signed certificate proves a file is unchanged since signing but shows as *unverified* in Acrobat; use a
certificate from a recognized authority for a signature readers trust. Details in
[docs/guides/signing.md](docs/guides/signing.md).

*Not affiliated with DocuSign or any other e-signature vendor. Product names are used only to describe what this
library is an alternative to.*

## Install

```bash
pip install .            # core: normalize, merge, rasterize, compose, fonts
pip install '.[sign]'    # + PAdES signing (pyHanko)
pip install '.[detect]'  # + ML form-field detection (rfdetr, PyTorch: a large install)
```

Python 3.10 or newer. Tested with PyMuPDF 1.24.10 and 2.2.

## Quickstart

### Unlock and normalize a PDF

```python
from pdfcompose import PdfNormalizer

result = PdfNormalizer().normalize("locked.pdf", password="secret")
open("clean.pdf", "wb").write(result.data)
print(result.was_encrypted, result.javascript_removed, result.pages_unrotated)
```

Output is unencrypted, repaired where possible, free of JavaScript, launch actions and attachments, and every
page has rotation 0. Wrong or missing passwords raise `PdfWrongPassword` / `PdfPasswordRequired`; unreadable
files raise `PdfCorruptError`.

### Merge PDFs and images

```python
from pdfcompose import PdfMerger

merged = (
    PdfMerger()
    .add_pdf("contract.pdf", pages="1-3,7")      # a selection is also an order: "3,1,2"
    .add_image("scan.jpg", page_size="a4")       # "fit", a3/a4/a5/letter/legal, or (width_pt, height_pt)
    .add_pdf(locked_bytes, password="secret")
    .build()
)
```

### Render pages to images

```python
from pdfcompose import PdfRasterizer

with PdfRasterizer("report.pdf") as r:
    print(r.page_sizes())                         # no rendering
    png = r.render(1, dpi=150)                    # RenderedPage(data, width, height, format)
    thumb = r.render(2, width_px=300, format="jpeg", quality=80)
```

A pixel cap (`max_pixels`, default 100 MP) refuses renders that would exhaust memory.

### Digital signatures

```python
from pdfcompose import SigningConfig, generate_self_signed_cert

generate_self_signed_cert("My Company Signer", passphrase="pw", path="signer.pfx")   # needs pdfcompose[sign]
config = SigningConfig(pfx_path="signer.pfx", passphrase="pw", reason="Approved", location="London")
```

A self-signed certificate proves the file is unchanged since signing, but PDF viewers show it as unverified.
Use a certificate from a recognized authority for a trusted signature.

### Place elements, then sign (or not)

```python
from pdfcompose import PdfComposer, Position, SigningConfig

composer = (
    PdfComposer()
    .add_pdf("contract.pdf")
    .add_image("scan.jpg", page_size="a4")
    .title("Signed contract")
    .text(1, "Approved", Position.pct(10, 80, 40, 4), font_family="tinos", bold=True)
    .checkbox(1, True, Position.pt(40, 40, 16, 16))
    .signature(2, "signature.png", Position(x="60%", y="85%", width="180px", height="60px"))
)
unsigned = composer.build()
signed = composer.build_signed(SigningConfig(pfx_path="signer.pfx", passphrase="pw"))
```

A `Position` is in points (`Position.pt`), CSS pixels (`Position.px`, 96 per inch) or percent of the page
(`Position.pct`), and each field can carry its own unit (`"60%"`, `"180px"`, `"12pt"`). The origin is the page's
top-left corner. Pages are numbered from 1 across the merged document. `composer.place(page, type, position, **fields)`
adds any element type, and `composer.compose()` also reports a SHA-256 and any elements that could not be drawn.

### Elements and fonts

```python
from pdfcompose import list_elements, list_fonts

for spec in list_elements():
    print(spec.type, spec.aliases, spec.fields)
print(list_fonts())          # ['arimo', 'carlito', 'cousine', 'tinos']
```

Unknown element types are rejected with the list of supported ones. The full table of element types, the fields each
one reads, positions and fonts is in [docs/elements-and-fonts.md](docs/elements-and-fonts.md) (generated from the
code). Arimo, Tinos, Cousine and Carlito ship inside the package under the SIL Open Font License, and
`register_font()` adds your own.

## More

- [Composing documents](docs/guides/composing.md): positions, manifests, `compose_document`
- [Digital signatures](docs/guides/signing.md)
- [Handling untrusted input](docs/guides/security.md): limits and the URL allowlist
- [Form-field detection](docs/guides/field-detection.md)
- [Changelog](CHANGELOG.md), [contributing](CONTRIBUTING.md), [security policy](SECURITY.md)

## Running it as a service

To call it over HTTP from another language, use `pdfcompose-service`, a separate project built on this library with
HMAC-authenticated endpoints and a Docker image. This package is only the library.

## License

[AGPL-3.0-only](LICENSE). The core dependency, [PyMuPDF](https://pymupdf.readthedocs.io/), is AGPL-3.0 (Artifex also
sells a commercial license), so this library is AGPL-3.0 too. In practice:

- Using it inside your own program or service means that program is covered by the AGPL, including the duty to offer
  the source to people who use it over a network (section 13).
- Programs that only call a service built on it over HTTP are not affected.
- Bundled fonts keep their own licenses; see [NOTICE](NOTICE).

This is a plain-language summary, not legal advice.
