# Elements and fonts

Generated from the registries in `pdfcompose.elements` and `pdfcompose.fonts`; do not edit by hand.

## Elements

Every element has a `type` and a `position` (see below). Types can also be given by an alias.

| Type | Aliases | Category | What it draws | `value` | Fields it reads |
|---|---|---|---|---|---|
| `text` | `date` | text | Text in a box, vertically centered and word-wrapped to the box width. | str | `value`, `font_family`, `font_size`, `font_color`, `font_style` |
| `note` | `prefilled_text`, `prefilled_number`, `prefilled_date` | text | Text in a box, aligned to the top and word-wrapped. | str | `value`, `font_family`, `font_size`, `font_color`, `font_style` |
| `checkbox` | none | choice | A box with a checkmark inside when the value is true. | bool | `value`, `font_color` |
| `choice` | `radio`, `dropdown`, `select` | choice | The selected option or options as text, joined with ', '. | str or list of str | `value`, `font_family`, `font_size`, `font_color`, `font_style` |
| `signature` | `initial`, `stamp` | image | A signature, initials or stamp image, fitted inside the box keeping its proportions. | data: URI or http(s) URL of an image | `value` |
| `image` | none | image | A photo or logo, fitted inside the box keeping its proportions. | data: URI or http(s) URL of an image | `value` |
| `attachment` | none | link | A labeled box that is a clickable link to a file. Without download_url it is just a label. | str (ignored; the label is drawn) | `label`, `download_url`, `fill_color`, `font_family`, `font_size`, `font_color`, `font_style` |
| `table` | none | table | A table with an optional header row, per-column widths and outer/row/column borders. | none (use `table`) | `table` |
| `line` | none | shape | A solid bar, optionally rotated around its center. fill_color defaults to black. | none | `fill_color`, `angle` |
| `badge` | none | shape | A colored label box with bold white text, drawn only when true. fill_color defaults to green. | bool | `value`, `label`, `fill_color`, `font_family`, `font_size` |

### Field reference

| Field | Meaning |
|---|---|
| `value` | the content; its shape depends on the type |
| `label` | text shown (attachment name, badge text) |
| `font_family` | one of the registered font families |
| `font_size` | CSS pixels (96 per inch), default 13 |
| `font_color` | hex color, default #000000 |
| `font_style` | list of bold, italic, underline |
| `fill_color` | hex background/fill color; default depends on the type |
| `angle` | degrees, rotates around the box center |
| `download_url` | URL the box links to |
| `table` | table configuration (columns, rows, borders) |

## Position

Origin is the top-left corner of the page; y grows downward.

| Form | Meaning |
|---|---|
| `Position.pt(x, y, width, height)` | points (1/72 inch) |
| `Position.px(x, y, width, height)` | CSS pixels, 96 per inch |
| `Position.pct(x, y, width, height)` | percent of the page (x, width: its width; y, height: its height) |
| `Position(x="60%", y="85%", width="180px", height=60)` | per-field units; a bare number uses `unit` |

## Fonts

| Family | Metric-compatible with | Variants |
|---|---|---|
| `arimo` | Arial | regular, bold, italic, bold italic |
| `carlito` | Calibri | regular, bold, italic, bold italic |
| `cousine` | Courier New | regular, bold, italic, bold italic |
| `tinos` | Times New Roman | regular, bold, italic, bold italic |

All four ship inside the package under the SIL Open Font License 1.1 and cover Latin (including Latin
Extended), Cyrillic and Greek. Hebrew, Arabic and CJK text is refused rather than drawn wrongly.
`register_font()` adds your own families.
