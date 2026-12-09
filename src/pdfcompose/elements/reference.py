"""Markdown reference of elements, fields and fonts, generated from the
registries so the documentation cannot drift from the code.

    python -c "from pdfcompose.elements import reference_markdown; print(reference_markdown())" \\
        > docs/elements-and-fonts.md
"""
from .. import fonts
from .registry import list_elements

_FIELD_NOTES = {
    "value": "the content; its shape depends on the type",
    "label": "text shown (attachment name, badge text)",
    "font_family": "one of the registered font families",
    "font_size": "CSS pixels (96 per inch), default 13",
    "font_color": "hex color, default #000000",
    "font_style": "list of bold, italic, underline",
    "fill_color": "hex background/fill color; default depends on the type",
    "angle": "degrees, rotates around the box center",
    "download_url": "URL the box links to",
    "table": "table configuration (columns, rows, borders)",
}


def reference_markdown() -> str:
    lines = [
        "# Elements and fonts",
        "",
        "Generated from the registries in `pdfcompose.elements` and `pdfcompose.fonts`; do not edit by hand.",
        "",
        "## Elements",
        "",
        "Every element has a `type` and a `position` (see below). Types can also be given by an alias.",
        "",
        "| Type | Aliases | Category | What it draws | `value` | Fields it reads |",
        "|---|---|---|---|---|---|",
    ]
    for spec in list_elements():
        aliases = ", ".join(f"`{a}`" for a in spec.aliases) or "none"
        fields = ", ".join(f"`{f}`" for f in spec.fields)
        lines.append(
            f"| `{spec.type}` | {aliases} | {spec.category} | {spec.summary} | {spec.value} | {fields} |"
        )
    lines += ["", "### Field reference", "", "| Field | Meaning |", "|---|---|"]
    for name, note in _FIELD_NOTES.items():
        lines.append(f"| `{name}` | {note} |")
    lines += [
        "",
        "## Position",
        "",
        "Origin is the top-left corner of the page; y grows downward.",
        "",
        "| Form | Meaning |",
        "|---|---|",
        "| `Position.pt(x, y, width, height)` | points (1/72 inch) |",
        "| `Position.px(x, y, width, height)` | CSS pixels, 96 per inch |",
        "| `Position.pct(x, y, width, height)` | percent of the page (x, width: its width; y, height: its height) |",
        '| `Position(x="60%", y="85%", width="180px", height=60)` | per-field units; a bare number uses `unit` |',
        "",
        "## Fonts",
        "",
        "| Family | Metric-compatible with | Variants |",
        "|---|---|---|",
    ]
    compatible = {"arimo": "Arial", "tinos": "Times New Roman", "cousine": "Courier New", "carlito": "Calibri"}
    for family in fonts.list_fonts():
        if family in compatible:
            lines.append(f"| `{family}` | {compatible[family]} | regular, bold, italic, bold italic |")
    lines += [
        "",
        "All four ship inside the package under the SIL Open Font License 1.1 and cover Latin (including Latin",
        "Extended), Cyrillic and Greek. Hebrew, Arabic and CJK text is refused rather than drawn wrongly.",
        "`register_font()` adds your own families.",
        "",
    ]
    return "\n".join(lines)
