# Form-field detection (optional, experimental)

> **Experimental.** Automated tests do not cover this module yet, and its API and output format may change in any
> release. It returns boxes and nearby label text, not ready-to-place elements. Check its results before using them.

`pdfcompose.detect` finds where fields should go on a flat (non-fillable) page: text boxes, checkboxes and radio
buttons, and signature areas. It runs a small object-detection model on a rendered image of the page.

```bash
pip install "pdfcompose[detect] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"     # pulls in rfdetr and PyTorch: a large install
```

Nothing in `import pdfcompose` loads this code, so the core package stays light.

## Use

```python notest
from pdfcompose import rasterize_page
from pdfcompose.detect.detector import load_model
from pdfcompose.detect.labeler import find_labels

pdf = open("form.pdf", "rb").read()
page = rasterize_page(pdf, 1, dpi=150)

model = load_model()                       # downloads the weights on first use
boxes = model.detect(page.data, confidence=0.4)
labels = find_labels(pdf, 1, page.width, page.height, boxes)

for box, label in zip(boxes, labels):
    print(box["class"], box["bbox_px"], box["confidence"], label)
```

- `detect()` returns one dict per detection: `class` (`"TextBox"`, `"ChoiceButton"` or `"Signature"`), `bbox_px`
  (`x`, `y`, `w`, `h` in pixels of the image you gave it) and `confidence`.
- `find_labels()` looks at the page's text layer for the words just above or to the left of each text box (for
  example "Date of birth"). It returns `None` for a box with no nearby text, and for scanned pages with no text
  layer. What a label means for your application is your decision.
- Convert pixel boxes to a `Position` with `Position.px(...)` if you rendered at 96 dpi, or divide by `dpi / 72` to
  get points.

## Model and licensing

The weights are the FFDetr checkpoint published by the [CommonForms](https://github.com/jbarrow/commonforms)
project, downloaded from Hugging Face on first use. Check that project's terms for your use case. The code here uses
[`rfdetr`](https://github.com/roboflow/rf-detr) directly instead of the `commonforms` package, for two reasons:

- `commonforms` imports `ultralytics` (AGPL-3.0) at module level and requires it, even when you do not use the YOLO
  detector. Going through `rfdetr` avoids that dependency.
- Its FFDetr wrapper resizes each page image to 1024x1024 before calling `predict()`, then divides the returned boxes
  by the original page size. `predict()` already scales boxes back to the size of the image it was given, so those
  coordinates come out wrong. `pdfcompose` passes the full-resolution image and uses the boxes as returned.
