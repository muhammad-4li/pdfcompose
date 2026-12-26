# Getting started

This guide takes you from nothing to a filled-in, signed PDF.

## 1. Install

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install "pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"
```

Leave out `[sign]` if you don't need digital signatures. To use it in a project, put the same quoted text on its own
line in `requirements.txt`, without the quotes.

## 2. Put text on a PDF

Save any PDF as `contract.pdf` next to your script, then run:

```python
from pdfcompose import PdfComposer, Position

composer = PdfComposer().add_pdf("contract.pdf")
composer.text(1, "Approved", Position.pct(10, 10, 40, 5), font_size=18, bold=True)

open("out.pdf", "wb").write(composer.build())
```

`text(1, ...)` means page 1. `Position.pct(10, 10, 40, 5)` is a box that starts 10% from the left and 10% from the top,
40% of the page wide and 5% high.

## 3. Add more elements

```python
composer.checkbox(1, True, Position.pct(10, 18, 3, 2))
composer.signature(1, "signature.png", Position.pct(60, 80, 25, 8))
composer.place(1, "badge", Position.pct(75, 5, 15, 3), value=True, label="PAID", fill_color="#15803d")
```

`text`, `checkbox`, `image` and `signature` have their own methods. Use `place()` for every other type; they are all in
the [elements reference](elements-and-fonts.md).

## 4. Check what was drawn

An element that can't be drawn, such as a broken image, is skipped instead of failing the whole document. `compose()`
tells you about it:

```python
result = composer.compose()
if result.skipped:
    print("not drawn:", result.skipped)
open("out.pdf", "wb").write(result.data)
```

## 5. Sign it

```python
from pdfcompose import SigningConfig

signed = composer.build_signed(SigningConfig.self_signed("My Company"))
open("signed.pdf", "wb").write(signed)
```

This creates a throwaway certificate, so a PDF viewer will say the signer is not verified. That is expected. For real
documents, load your own certificate: see [digital signatures](guides/signing.md).

## A complete example

[examples/service_agreement.py](../examples/service_agreement.py) builds a whole page with a table, checkboxes and two
signatures. It needs no input files.

## Next

- [Unlock, merge and render files](guides/files.md)
- [Positions, manifests and fonts](guides/composing.md)
- [Accepting files from users safely](guides/security.md)
- [Help with common errors](help.md)
