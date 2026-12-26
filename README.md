<div align="center">

# pdfcompose

**The open-source PDF toolkit for Python: unlock, merge, fill in and digitally sign documents.**

A self-hosted alternative to the PDF and signing core of DocuSign-style products.

[![CI](https://github.com/muhammad-4li/pdfcompose/actions/workflows/ci.yml/badge.svg)](https://github.com/muhammad-4li/pdfcompose/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pdfcompose)](https://pypi.org/project/pdfcompose/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](https://github.com/muhammad-4li/pdfcompose/blob/main/pyproject.toml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](https://github.com/muhammad-4li/pdfcompose/blob/main/LICENSE)

[Getting started](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/getting-started.md) ·
[Guides](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/README.md) ·
[Elements and fonts](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/elements-and-fonts.md) ·
[Help](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/help.md) ·
[HTTP service](https://github.com/muhammad-4li/pdfcompose-service)

<img src="https://raw.githubusercontent.com/muhammad-4li/pdfcompose/main/docs/assets/example-agreement.png" width="620" alt="A one-page service agreement with a table, checkboxes, a badge and two signatures, made with pdfcompose">

<sub>Everything on this page was placed by pdfcompose. See <a href="https://github.com/muhammad-4li/pdfcompose/blob/main/examples/service_agreement.py">the code</a>.</sub>

</div>

## Features

| | What you can do | Class |
|---|---|---|
| **Unlock and clean** | Open password-protected PDFs, repair damaged ones, remove scripts and attachments, fix page rotation | `PdfNormalizer` |
| **Merge** | Combine PDFs and images into one file; choose and reorder pages | `PdfMerger` |
| **Compose** | Place text, tables, checkboxes, images, signatures and more on any page | `PdfComposer` |
| **Sign** | Seal the finished PDF with a PAdES digital signature | `SigningConfig` |
| **PDF to image** | Render pages to PNG or JPEG | `PdfRasterizer` |
| **Detect fields** *(experimental)* | Find where form fields belong on a flat page, with an ML model | `pdfcompose.detect` |

Fonts are included, nothing is read from environment variables, and no file leaves your machine.

## Install

```bash
pip install "pdfcompose[sign]"
```

Python 3.10 or newer. Tested with PyMuPDF 1.24.10, 1.28.2 and 2.3.

| Extra | Adds |
|---|---|
| none | everything except signing and field detection |
| `[sign]` | digital signatures and certificate generation (pyHanko) |
| `[detect]` | experimental field detection (PyTorch; a large install) |

## Quickstart

Fill in a contract and sign it:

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

open("contract-filled.pdf", "wb").write(composer.build())

# A self-signed certificate, for trying it out:
signed = composer.build_signed(SigningConfig.self_signed("My Company"))
open("contract-signed.pdf", "wb").write(signed)
```

Pages are numbered from 1 across everything you added. Positions start at the top-left corner of the page, in points
(`Position.pt`), pixels (`Position.px`) or percent (`Position.pct`).

New here? The [getting started guide](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/getting-started.md)
goes step by step.

## More examples

### Unlock a password-protected PDF

```python
from pdfcompose import PdfNormalizer

result = PdfNormalizer().normalize("locked.pdf", password="secret")
open("clean.pdf", "wb").write(result.data)
print(result.was_encrypted, result.javascript_removed, result.pages_unrotated)
```

You need the password: this library does not break encryption.

### Merge PDFs and images

```python
from pdfcompose import PdfMerger

merged = (
    PdfMerger()
    .add_pdf("contract.pdf", pages="1-3,7")      # also sets the order: "3,1,2"
    .add_image("scan.jpg", page_size="a4")
    .add_pdf(locked_bytes, password="secret")
    .build()
)
```

### Turn pages into images

```python
from pdfcompose import PdfRasterizer

with PdfRasterizer("report.pdf") as pdf:
    page = pdf.render(1, dpi=150)
    thumbnail = pdf.render(2, width_px=300, format="jpeg", quality=80)

open("page-1.png", "wb").write(page.data)
```

### See every element and font

```python
from pdfcompose import list_elements, list_fonts

for spec in list_elements():
    print(spec.type, spec.aliases, spec.fields)
print(list_fonts())          # ['arimo', 'carlito', 'cousine', 'tinos']
```

| Elements | Included fonts |
|---|---|
| `text` `note` `checkbox` `choice` `signature` `image` `attachment` `table` `line` `badge` | Arimo (like Arial), Tinos (like Times New Roman), Cousine (like Courier New), Carlito (like Calibri) |

Add your own fonts with `register_font()`. Dates, emails and numbers are placed as `text`.

## An open-source alternative to the DocuSign PDF core

If you are building document signing into your own product, this library covers the PDF part, on your own servers:

| A signing product needs to | pdfcompose |
|---|---|
| Accept uploaded PDFs, including protected ones (with the password) | Yes |
| Combine PDFs and images into one document | Yes |
| Show pages in a browser as images | Yes |
| Place text, dates, checkboxes, initials and signature images | Yes |
| Seal the finished file with a digital signature | Yes |
| Invite signers, send email, check identity, keep an audit trail | No, your application does this |

A self-signed certificate shows that a file has not changed, but PDF viewers mark the signer as *not verified*. For a
signature that readers trust, use a certificate from a recognized authority. See
[digital signatures](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/signing.md).

## Not using Python?

[pdfcompose-service](https://github.com/muhammad-4li/pdfcompose-service) puts these features behind an HTTP API with
HMAC tokens and a Dockerfile, so you can call them from PHP, Node, Go or anything else.

## Documentation

| | |
|---|---|
| [Getting started](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/getting-started.md) | Install and make your first document |
| [Unlock, merge and render](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/files.md) | Working with whole files |
| [Composing documents](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/composing.md) | Positions, elements, manifests, fonts |
| [Digital signatures](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/signing.md) | Certificates, and what a signature proves |
| [Untrusted input](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/security.md) | Limits and URL allowlists |
| [Field detection](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/field-detection.md) | The experimental ML extra |
| [Elements and fonts](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/elements-and-fonts.md) | Full reference |
| [Help](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/help.md) | Common errors and questions |

## Contributing

Bug reports, fixes and documentation improvements are welcome. Start with
[CONTRIBUTING.md](https://github.com/muhammad-4li/pdfcompose/blob/main/CONTRIBUTING.md), and report security problems
as described in [SECURITY.md](https://github.com/muhammad-4li/pdfcompose/blob/main/SECURITY.md). Changes are listed in
the [changelog](https://github.com/muhammad-4li/pdfcompose/blob/main/CHANGELOG.md).

## License

[AGPL-3.0-only](https://github.com/muhammad-4li/pdfcompose/blob/main/LICENSE), because the core dependency,
[PyMuPDF](https://pymupdf.readthedocs.io/), is AGPL-3.0. In practice:

- If you use this library in a program that you distribute or offer over a network, the AGPL applies to that program,
  including the duty to offer its source code.
- A program that only calls a separate service over HTTP is not affected.
- The included fonts have their own open license; see
  [NOTICE](https://github.com/muhammad-4li/pdfcompose/blob/main/NOTICE).

This is a summary, not legal advice.

*Not affiliated with DocuSign or any other e-signature vendor. Product names only describe what this library is an
alternative to.*
