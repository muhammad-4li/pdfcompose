"""
Native table drawing using a "one-sided border" algorithm.

One-sided rule:
  top    -> outer border if first table row (header, or first body row when no
            header), else the row-border style
  left   -> outer border if first column, else the column-border style
  right  -> outer border only on the last column, otherwise no line
  bottom -> outer border only on the last table row, otherwise no line
This means every interior shared edge is drawn by exactly one of its two
neighboring cells, avoiding the double-thickness-line artifact a naive
per-cell full-border approach would produce.
"""
import pymupdf as fitz

from .color import dash_for_style, hex_to_rgb01
from .geometry import px_to_pt
from .schema import TableConfig
from .text_render import LINE_HEIGHT_RATIO, draw_text_in_rect, line_count_for

_Side = str | None  # "outer" | "row" | "col" | None

# Matches draw_text_in_rect()'s own h_padding_pt default (used for every
# other text-bearing element) — kept as one constant so a
# row's computed height and the text actually drawn into it agree on how
# much horizontal room is available for wrapping.
_CELL_H_PADDING_PT = 2.0
_CELL_V_PADDING_PT = px_to_pt(4)  # 2px top + 2px bottom


def _cell_sides(
    is_first_table_row: bool, is_last_table_row: bool, c_idx: int, last_col_idx: int
) -> tuple[_Side, _Side, _Side, _Side]:
    top = "outer" if is_first_table_row else "row"
    left = "outer" if c_idx == 0 else "col"
    right = "outer" if c_idx == last_col_idx else None
    bottom = "outer" if is_last_table_row else None
    return top, left, right, bottom


def _col_widths_pt(table: TableConfig, total_width_pt: float, col_count: int) -> list[float]:
    if table.auto_col_width or not table.col_widths_px:
        return [total_width_pt / col_count] * col_count
    widths = [px_to_pt(w or 100) for w in table.col_widths_px[:col_count]]
    while len(widths) < col_count:
        widths.append(px_to_pt(100))
    return widths


def _row_height_pt(
    texts: list[str], col_widths_pt: list[float], table: TableConfig, bold: bool, min_row_height_pt: float
) -> float:
    """Content-driven row height, like a browser's table layout: a row grows
    to fit its tallest wrapped cell and never shrinks below the configured
    minimum (row_height_px), rather than using one fixed height for every row
    regardless of content.
    """
    max_lines = 1
    italic = "italic" in table.font_style
    fontsize_pt = px_to_pt(table.font_size)
    for text, col_width_pt in zip(texts, col_widths_pt, strict=False):
        if not text:
            continue
        max_width_pt = max(col_width_pt - 2 * _CELL_H_PADDING_PT, 0.01)
        max_lines = max(max_lines, line_count_for(text, max_width_pt, table.font_family, bold, italic, fontsize_pt))

    content_height_pt = max_lines * fontsize_pt * LINE_HEIGHT_RATIO + _CELL_V_PADDING_PT
    return max(min_row_height_pt, content_height_pt)


def draw_table(page: fitz.Page, origin_pt: fitz.Point, width_pt: float, table: TableConfig) -> None:
    col_count = max(1, len(table.col_headers), max((len(row) for row in table.cell_data), default=0))
    last_col_idx = col_count - 1
    col_widths_pt = _col_widths_pt(table, width_pt, col_count)
    min_row_height_pt = px_to_pt(table.row_height_px)

    def border_spec(kind: str):
        color = getattr(table, f"border_{kind}_color")
        width_px = getattr(table, f"border_{kind}_width_px")
        style = getattr(table, f"border_{kind}_style")
        return (hex_to_rgb01(color), px_to_pt(width_px), dash_for_style(style), style)

    border_specs = {kind: border_spec(kind) for kind in ("outer", "row", "col")}

    def draw_cell(
        x: float, y: float, w: float, h: float, text: str, bold_header: bool,
        sides: tuple[_Side, _Side, _Side, _Side], bg_hex: str | None,
    ) -> None:
        rect = fitz.Rect(x, y, x + w, y + h)
        if bg_hex:
            page.draw_rect(rect, color=None, fill=hex_to_rgb01(bg_hex), fill_opacity=1)

        edges = {
            "top": (fitz.Point(x, y), fitz.Point(x + w, y)),
            "left": (fitz.Point(x, y), fitz.Point(x, y + h)),
            "right": (fitz.Point(x + w, y), fitz.Point(x + w, y + h)),
            "bottom": (fitz.Point(x, y + h), fitz.Point(x + w, y + h)),
        }
        for side_name, which in zip(("top", "left", "right", "bottom"), sides, strict=True):
            if which is None:
                continue
            color, line_width_pt, dash, style_name = border_specs[which]
            if style_name == "none" or line_width_pt <= 0:
                continue
            p1, p2 = edges[side_name]
            page.draw_line(p1, p2, color=color, width=max(line_width_pt, 0.1), dashes=dash)

        font_style = list(table.font_style)
        if bold_header:
            font_style = font_style + ["bold"]
        draw_text_in_rect(page, rect, text, table.font_size, table.font_color, table.font_family, font_style)

    x0, y0 = origin_pt.x, origin_pt.y
    y = y0

    data_row_count = len(table.cell_data)
    is_last_table_row_if_no_body = data_row_count == 0

    if table.has_header and table.col_headers:
        header_row_height_pt = _row_height_pt(table.col_headers, col_widths_pt, table, True, min_row_height_pt)
        x = x0
        for c_idx, header in enumerate(table.col_headers):
            w = col_widths_pt[c_idx]
            sides = _cell_sides(True, is_last_table_row_if_no_body, c_idx, last_col_idx)
            draw_cell(x, y, w, header_row_height_pt, header, True, sides, table.header_bg_color)
            x += w
        y += header_row_height_pt

    last_data_row_idx = data_row_count - 1
    for r_idx, row in enumerate(table.cell_data):
        is_first_table_row = r_idx == 0 and not table.has_header
        is_last_table_row = r_idx == last_data_row_idx
        row_height_pt = _row_height_pt(row, col_widths_pt, table, False, min_row_height_pt)
        x = x0
        for c_idx in range(col_count):
            cell_text = row[c_idx] if c_idx < len(row) else ""
            w = col_widths_pt[c_idx]
            sides = _cell_sides(is_first_table_row, is_last_table_row, c_idx, last_col_idx)
            draw_cell(x, y, w, row_height_pt, cell_text, False, sides, None)
            x += w
        y += row_height_pt
