"""HTML generation from text blocks and tables. Inline styles, rowspan/colspan."""


def build_html(paragraphs, tables=None):
    """Assemble an HTML document from paragraphs and tables.

    Args:
        paragraphs: list[dict] from group_into_paragraphs():
            {"text": str, "is_heading": bool, "alignment": str}
        tables: list[dict] built by pipeline.convert_pdf() from
            table_extractor.detect_tables()/extract_table_text():
            {"page": int, "text": list[list[str]], "rows": int, "cols": int, "table": ExtractedTable}

    Returns:
        str — HTML code with inline styles.
    """
    parts = ['<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n']
    parts.append('<style>\n')
    parts.append('body { font-family: "Times New Roman", serif; font-size: 12pt; line-height: 1.5; }\n')
    parts.append('table { border-collapse: collapse; margin: 10px 0; }\n')
    parts.append('td, th { border: 1px solid #000; padding: 4px 8px; vertical-align: top; }\n')
    parts.append('</style>\n</head>\n<body>\n')

    for para in paragraphs:
        parts.extend(_render_paragraph(para))

    if tables:
        for table_info in tables:
            parts.extend(_render_table(table_info))

    parts.append('</body>\n</html>')
    return "".join(parts)


def _render_paragraph(para):
    """Generate the HTML for one paragraph."""
    text = para["text"]
    alignment = para.get("alignment", "left")
    is_heading = para.get("is_heading", False)

    if is_heading:
        # Heading — <h3> with inline styles
        align_attr = f' style="text-align: {alignment}; font-weight: bold;"'
        return [f'<h3{align_attr}>{_escape_html(text)}</h3>\n']

    # Regular paragraph
    align_map = {
        "left": "left",
        "center": "center",
        "right": "right",
        "justify": "justify",
    }
    align_val = align_map.get(alignment, "left")
    indent_class = ' style="text-indent: 1.25em;"' if para.get("is_indent") else ""

    # Split into lines (keep \n as <br>)
    lines = text.split("\n")
    formatted = "<br>\n".join(_escape_html(line) for line in lines)

    return [f'<p{indent_class} style="text-align: {align_val};">{formatted}</p>\n']


def _render_table(table_info):
    """Generate the HTML for a table with rowspan/colspan."""
    text_grid = table_info["text"]
    rows = len(text_grid)
    if rows == 0:
        return []

    cols = max(len(row) for row in text_grid) if text_grid else 0
    if cols == 0:
        return []

    # Detect merged cells (rowspan/colspan) by analysing empty cells
    rowspan_map, colspan_map = _detect_merged_cells(text_grid)

    parts = [f'<table style="width: 100%; margin: 10px 0;">\n']

    for r in range(rows):
        parts.append(f'<tr>\n')
        for c in range(cols):
            # Skip cells covered by a rowspan/colspan from an earlier cell
            if (r, c) in rowspan_map or (r, c) in colspan_map:
                continue

            cell_text = text_grid[r][c] if c < len(text_grid[r]) else None
            cell_html = _escape_html(cell_text) if cell_text else ""

            # Determine rowspan and colspan
            rs = rowspan_map.get((r, c), 1)
            cs = colspan_map.get((r, c), 1)

            attrs = []
            if rs > 1:
                attrs.append(f'rowspan="{rs}"')
            if cs > 1:
                attrs.append(f'colspan="{cs}"')

            attr_str = f' {" ".join(attrs)}' if attrs else ""
            parts.append(
                f'<td{attr_str} style="border: 1px solid #000; padding: 4px 8px; vertical-align: top;">'
                f'{cell_html}</td>\n'
            )

        parts.append('</tr>\n')

    parts.append('</table>\n')
    return parts


def _detect_merged_cells(text_grid):
    """Detect merged cells from empty cells next to filled ones.

    Simple heuristic: if a cell is filled and the cell to its right/below
    is empty, it may be part of a merged region.

    Returns:
        tuple[dict, dict] — {(r,c): rowspan}, {(r,c): colspan}
    """
    rows = len(text_grid)
    if rows == 0:
        return {}, {}

    cols = max(len(row) for row in text_grid) if text_grid else 0
    if cols == 0:
        return {}, {}

    rowspan_map = {}
    colspan_map = {}

    # Walk through every cell
    for r in range(rows):
        for c in range(cols):
            if not _is_cell_empty(text_grid, r, c):
                # Check colspan (horizontal merge)
                cs = 1
                while c + cs < cols and _is_cell_empty(text_grid, r, c + cs):
                    cs += 1
                if cs > 1:
                    colspan_map[(r, c)] = cs
                    for k in range(1, cs):
                        colspan_map[(r, c + k)] = 0  # mark as covered

                # Check rowspan (vertical merge)
                rs = 1
                while r + rs < rows and _is_cell_empty(text_grid, r + rs, c):
                    rs += 1
                if rs > 1:
                    rowspan_map[(r, c)] = rs
                    for k in range(1, rs):
                        rowspan_map[(r + k, c)] = 0  # mark as covered

    return rowspan_map, colspan_map


def _is_cell_empty(text_grid, r, c):
    """Check whether a cell is empty."""
    if r >= len(text_grid) or c >= len(text_grid[r]):
        return True
    val = text_grid[r][c]
    return val is None or (isinstance(val, str) and val.strip() == "")


def _escape_html(text):
    """Escape HTML entities. A missing value stays missing."""
    if text is None:
        return None
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
