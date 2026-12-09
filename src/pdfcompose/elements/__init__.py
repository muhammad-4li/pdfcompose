"""Element catalog. Drawing lives in `pdfcompose.elements.draw` (kept out of
this package's namespace so that `pdfcompose.schema` can import the registry
without a cycle)."""
from .reference import reference_markdown
from .registry import ElementSpec, UnknownElementError, get_element, list_elements, resolve_type

__all__ = [
    "ElementSpec",
    "UnknownElementError",
    "get_element",
    "list_elements",
    "reference_markdown",
    "resolve_type",
]
