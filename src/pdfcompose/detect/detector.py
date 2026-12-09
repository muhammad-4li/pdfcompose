"""
Field detector built directly on `rfdetr` (Apache-2.0), using the FFDetr
weights from the CommonForms project (github.com/jbarrow/commonforms).

Deliberately does NOT install/import the `commonforms` PyPI package itself:
its `inference.py` unconditionally imports `ultralytics` at module top level
(regardless of which detector class you actually want), and `ultralytics` is
AGPL-3.0, which this optional detection component deliberately avoids pulling
in. `rfdetr`'s own dependency chain (rfdetr, supervision, torch,
torchvision, huggingface_hub, Pillow) is fully permissive (Apache-2.0/MIT/BSD).
Confirmed via `pip show <pkg>` against a live install in this environment.

Also deliberately differs from commonforms' own `FFDetrDetector.extract_widgets()`
in one way: that method manually resizes each page image to 1024x1024 *before*
calling `model.predict()`, then divides the returned box coordinates by the
*original* (pre-resize) page dimensions — a units mismatch, confirmed by reading
rfdetr's `predict()` source (`rfdetr/detr.py`), which tracks each input image's
size *before its own internal resize* and rescales detections back to that size.
Since commonforms feeds predict() the manually-resized 1024x1024 image, its
returned boxes are already in 1024-scale, not original-page-scale — dividing by
the original width/height there is wrong. We avoid this by never manually
resizing: pass the original full-resolution image directly to predict() and let
it handle its own resize/rescale round-trip, which is self-consistent.
"""
from __future__ import annotations

import io

from huggingface_hub import hf_hub_download
from PIL import Image

# The only 3 classes this model distinguishes — matches commonforms' own
# id_to_cls mapping for the FFDetr checkpoint. Anything else is dropped rather
# than guessed. Mapping these detector classes to the host application's own
# generic field types (text, checkbox, signature, ...) is the caller's job,
# not this module's.
ID_TO_CLASS = {0: "TextBox", 1: "ChoiceButton", 2: "Signature"}


class Model:
    def __init__(self, repo_id: str = "jbarrow/FFDetr", filename: str = "FFDetr.pth"):
        from rfdetr import RFDETRMedium  # heavy import, deferred on purpose

        weights_path = hf_hub_download(repo_id=repo_id, filename=filename)
        self._model = RFDETRMedium(pretrain_weights=weights_path)

    def detect(self, image_bytes: bytes, confidence: float = 0.4) -> list[dict]:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")

        predictions = self._model.predict([image], threshold=confidence)
        detections = predictions[0] if isinstance(predictions, list) else predictions
        detections = detections.with_nms(threshold=0.1, class_agnostic=True)

        results = []
        for i, class_id in enumerate(detections.class_id):
            class_name = ID_TO_CLASS.get(int(class_id))
            if class_name is None:
                continue

            x0, y0, x1, y1 = detections.xyxy[i]
            confidence_score = (
                float(detections.confidence[i]) if detections.confidence is not None else None
            )

            results.append(
                {
                    "class": class_name,
                    "bbox_px": {
                        "x": float(x0),
                        "y": float(y0),
                        "w": float(x1 - x0),
                        "h": float(y1 - y0),
                    },
                    "confidence": confidence_score,
                }
            )
        return results


def load_model() -> Model:
    return Model()
