# Composing documents

`PdfComposer` merges PDFs and images, places elements on the pages, and returns one PDF. Underneath it sits
`compose_document()`, which takes a declarative manifest. Use the builder in Python code; use the manifest when the
layout is data (stored, sent over a network, produced by another program).

## The builder

```python
from pdfcompose import PdfComposer, Position

composer = (
    PdfComposer()
    .add_pdf("contract.pdf")
    .add_image("scan.jpg", page_size="a4")
    .title("Reviewed contract")
    .text(1, "Reviewed", Position.pct(10, 5, 30, 4), font_family="arimo", bold=True)
    .checkbox(1, True, Position.pt(40, 60, 16, 16))
)
result = composer.compose()
open("out.pdf", "wb").write(result.data)
print(result.sha256, result.skipped)
```

- Pages are numbered from 1 across the merged document, in the order the files were added.
- `compose()` returns a `ComposeResult` with the PDF bytes, a SHA-256 of them, and `skipped`: the elements that could
  not be drawn (for example an image that could not be decoded), as `type` or `type:subtype` labels. `build()` returns only the bytes.
- Inputs are normalized first (unlocked, repaired, JavaScript and attachments removed, rotation flattened). Pass
  `PdfComposer(normalize=False)` to skip that when your inputs are already clean.
- `place(page, type, position, **fields)` adds any element type; `text`, `checkbox`, `image` and `signature` are
  shortcuts. The element types and the fields each one reads are listed in
  [elements-and-fonts.md](../elements-and-fonts.md).

## Positions

A `Position` is a box on a page: `x`, `y`, `width`, `height`. The origin is the top-left corner of the page.

| Constructor | Unit |
|---|---|
| `Position.pt(x, y, w, h)` | points, 1/72 inch |
| `Position.px(x, y, w, h)` | CSS pixels, 96 per inch |
| `Position.pct(x, y, w, h)` | percent of the page's width (x, width) or height (y, height) |

Each field may also carry its own unit as a string: `Position(x="60%", y="85%", width="180px", height="60px")`.
`position.resolve(page_width_pt, page_height_pt)` gives the box in points.

## Composing from a manifest

```python
from pdfcompose import (
    ComposeManifest, ElementIn, FileSource, PageIn, Position, compose_document,
)

manifest = ComposeManifest(
    document_id="demo-1",
    document_name="Demo",
    files={"base": FileSource(type="pdf", content=open("contract.pdf", "rb").read())},
    pages=[
        PageIn(
            source_file_id="base",
            source_page_no=1,
            width_px=794,
            height_px=1123,
            elements=[ElementIn(type="text", position=Position.pct(10, 10, 40, 5), value="Hello")],
        )
    ],
)
pdf_bytes, sha256, skipped = compose_document(manifest)
print(sha256, skipped)
```

- `files` maps an id to a `FileSource`: either `content` (bytes, never serialized) or `url` (fetched over HTTP).
- Each `PageIn` picks one page of one file (`source_file_id`, `source_page_no`), may rotate it (`angle`), and
  lists its elements. `width_px` and `height_px` are the page size the element coordinates were authored against.
- `compose_document` returns `(pdf_bytes, sha256, skipped)`. `sha256` is `None` when the manifest sets
  `want_hash=False`. Set `apply_digital_signature=True` and pass `signing=SigningConfig(...)` to sign the result;
  asking for a signature without a config raises `ComposeError`.
- `ComposeManifest` is a Pydantic model, so `ComposeManifest.model_validate(json_data)` accepts a manifest that
  arrived as JSON. Element types are validated against the registry, and unknown types are rejected with the list of
  supported ones.
- `ComposeOptions(hard_timeout_seconds=..., max_asset_bytes=..., allowed_asset_hosts=...)` sets limits; see the
  [security notes](security.md).

## Fonts

`arimo` (sans-serif), `tinos` (serif), `cousine` (monospace) and `carlito` (a Calibri-compatible sans) ship inside
the package, each with regular, bold, italic and bold italic. `register_font(...)` adds your own family, and
`list_fonts()` shows what is available.
