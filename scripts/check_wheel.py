"""Checks a built wheel: the bundled fonts and their license texts are inside,
and test or planning files are not. Usage: python scripts/check_wheel.py dist/*.whl"""
import sys
import zipfile

REQUIRED = [
    f"pdfcompose/fonts/data/{family}-{variant}.ttf"
    for family in ("Arimo", "Tinos", "Cousine", "Carlito")
    for variant in ("Regular", "Bold", "Italic", "BoldItalic")
] + [
    "pdfcompose/fonts/data/LICENSE-croscore.txt",
    "pdfcompose/fonts/data/LICENSE-carlito.txt",
    "pdfcompose/__init__.py",
    "pdfcompose/elements/registry.py",
]
FORBIDDEN_PREFIXES = ("tests/", "docs/", "service-staging/", "scripts/", ".github/")


def main(path: str) -> int:
    names = zipfile.ZipFile(path).namelist()
    missing = [name for name in REQUIRED if name not in names]
    leaked = [name for name in names if name.startswith(FORBIDDEN_PREFIXES)]
    if missing:
        print(f"{path}: missing {missing}")
    if leaked:
        print(f"{path}: unexpected files {leaked}")
    if not missing and not leaked:
        print(f"{path}: ok ({len(names)} files)")
    return 1 if missing or leaked else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: check_wheel.py <wheel>")
    sys.exit(main(sys.argv[1]))
