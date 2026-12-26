"""Runs every ```python block in README.md and the runnable guides against
sample files, so the documented examples cannot rot. (A block fenced as
```python notest is not run.) The blocks use these inputs: contract.pdf,
report.pdf, locked.pdf (password "secret"), scan.jpg, signature.png, and the
variable `locked_bytes`."""
import os
import re
import subprocess
import sys

import pymupdf
import pytest
from PIL import Image

ROOT = os.path.join(os.path.dirname(__file__), "..")
DOCS = [
    "README.md",
    "docs/getting-started.md",
    "docs/guides/files.md",
    "docs/guides/composing.md",
    "docs/guides/signing.md",
]


def _blocks(doc: str) -> list[str]:
    path = os.path.join(ROOT, doc)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return re.findall(r"```python\n(.*?)```", f.read(), re.S)


def _make_pdf(label: str, pages: int):
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page(width=595, height=842).insert_text((50, 80), f"{label}{i + 1}", fontsize=20)
    return doc


@pytest.fixture
def sample_dir(tmp_path, monkeypatch):
    _make_pdf("C", 8).save(tmp_path / "contract.pdf")
    _make_pdf("R", 3).save(tmp_path / "report.pdf")
    _make_pdf("L", 1).save(
        tmp_path / "locked.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner"
    )
    Image.new("RGB", (800, 600), "teal").save(tmp_path / "scan.jpg")
    Image.new("RGBA", (180, 60), (0, 0, 200, 255)).save(tmp_path / "signature.png")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("doc", DOCS)
def test_doc_has_python_examples(doc):
    blocks = _blocks(doc)
    if not blocks:
        pytest.skip(f"{doc} is not part of this checkout")
    assert len(blocks) >= (5 if doc == "README.md" else 2)


@pytest.mark.parametrize("doc", DOCS)
def test_every_doc_example_runs(doc, sample_dir):
    blocks = _blocks(doc)
    if not blocks:
        pytest.skip(f"{doc} is not part of this checkout")
    # Blocks share one namespace, in order, like a reader following along
    # (a signing example creates a .pfx that a later example uses).
    namespace = {"locked_bytes": (sample_dir / "locked.pdf").read_bytes()}
    for index, code in enumerate(blocks):
        exec(compile(code, f"{doc} python block {index}", "exec"), namespace)  # noqa: S102


def test_the_example_script_runs(tmp_path):
    script = os.path.join(ROOT, "examples", "service_agreement.py")
    if not os.path.exists(script):
        pytest.skip("examples are not part of this checkout")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    subprocess.run([sys.executable, script, str(tmp_path)], check=True, env=env)
    assert b"/ByteRange" in (tmp_path / "agreement-signed.pdf").read_bytes()
