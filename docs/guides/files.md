# Unlock, merge and render files

These three classes work on whole files. Each accepts a path, `bytes` or an open file object.

## Unlock and clean: `PdfNormalizer`

```python
from pdfcompose import PdfNormalizer, PdfPasswordRequired, PdfWrongPassword

try:
    result = PdfNormalizer().normalize("locked.pdf", password="secret")
except PdfPasswordRequired:
    print("this PDF needs a password")
except PdfWrongPassword:
    print("that password is wrong")
else:
    open("clean.pdf", "wb").write(result.data)
    print(result.page_count, result.was_encrypted, result.was_repaired)
```

The result is an ordinary PDF: not encrypted, repaired where possible, and with every page upright. These options turn
individual steps on or off:

| Option | Default | Effect |
|---|---|---|
| `strip_javascript` | `True` | removes JavaScript and actions that start programs |
| `strip_embedded_files` | `True` | removes attached files |
| `flatten_rotation` | `True` | turns page content so every page has rotation 0 |
| `strip_metadata` | `False` | removes title, author and other metadata |

Un-rotating a page drops its annotations other than links. `normalize_pdf(source, password)` is a shortcut that returns
only the bytes.

## Merge: `PdfMerger`

```python
from pdfcompose import PdfMerger

merger = PdfMerger()
merger.add_pdf("contract.pdf", pages="1-3,7")
merger.add_image("scan.jpg", page_size="a4", margin_pt=36)
print(merger.page_count)
open("merged.pdf", "wb").write(merger.build())
```

**Choosing pages.** `pages` takes numbers and ranges, and the order you write is the order you get.

| `pages` | Result |
|---|---|
| left out | every page |
| `"1-3,7"` | pages 1, 2, 3 and 7 |
| `"3,1,2"` | page 3, then 1, then 2 |
| `"8-"` | page 8 to the end |
| `[2, 4]` | pages 2 and 4 |

**Image pages.** JPEG, PNG, WebP, GIF, BMP and TIFF are supported. `page_size` is `"fit"` (the page takes the image's
size), `"a3"`, `"a4"`, `"a5"`, `"letter"`, `"legal"`, or `(width, height)` in points. Phone photos are turned the right
way up.

`merge_pdfs("a.pdf", "b.pdf")` is a shortcut for joining whole PDFs.

## Render to images: `PdfRasterizer`

```python
from pdfcompose import PdfRasterizer

with PdfRasterizer("report.pdf") as pdf:
    for number, page in enumerate(pdf.render_all(dpi=100), start=1):
        open(f"page-{number}.png", "wb").write(page.data)
    print(pdf.page_sizes()[0])          # sizes in points, without rendering
```

`render()` takes `dpi` (150 by default) or `width_px`, `format="png"` or `"jpeg"`, and `quality` for JPEG. A page that
would exceed `max_pixels` (100 million by default) raises `PdfLimitError`.
