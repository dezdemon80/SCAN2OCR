"""Page layout analysis: paragraphs, first-line indents, alignment."""


def analyze_layout(lines, page_width=None):
    """Analyze the position of text blocks on the page.

    Args:
        lines: list[dict] from ocr_engine.detect_lines(), each element:
            {"line": str, "y1": int, "x1": int, "x2": int, "confidence": float}
        page_width: page width in pixels (used to determine alignment).

    Returns:
        list[dict] — blocks with layout attributes:
            {
                "text": str,
                "y1": int,
                "x1": int,
                "x2": int,
                "is_heading": bool,       # heading (short, bold/large)
                "is_indent": bool,         # first-line indent
                "alignment": str,          # left | center | right | justify
                "block_type": str,         # heading | paragraph | table_caption | other
            }
    """
    if not lines:
        return []

    # Typical line width for the heuristic
    avg_width = sum(l["x2"] - l["x1"] for l in lines) / len(lines)

    results = []
    prev_line = None

    for line in lines:
        block = {
            "text": line["line"],
            "y1": line["y1"],
            "x1": line["x1"],
            "x2": line["x2"],
            "confidence": line["confidence"],
            "is_heading": False,
            "is_indent": False,
            "alignment": "left",
            "block_type": "paragraph",
        }

        # --- First-line indent detection ---
        if prev_line is not None:
            indent = line["x1"] - prev_line["x1"]
            # Indent > 20px and not a heading — treat as a first-line indent
            if indent > 20 and abs(line["x2"] - line["x1"]) >= avg_width * 0.5:
                block["is_indent"] = True

        # --- Alignment detection ---
        if page_width is not None and page_width > 0:
            margin_left = line["x1"]
            margin_right = page_width - line["x2"]
            text_width = line["x2"] - line["x1"]

            if text_width < page_width * 0.6:
                # Short line — check its alignment
                if abs(margin_left - margin_right) < 15:
                    block["alignment"] = "center"
                elif margin_right < margin_left:
                    block["alignment"] = "right"
                else:
                    block["alignment"] = "left"
            else:
                block["alignment"] = "justify"

        # --- Heading detection ---
        text_len = len(line["line"].split())
        if text_len <= 8 and line["confidence"] > 85:
            # Short line with high confidence — potential heading
            # Make sure it is not a page number or a running header
            stripped = line["line"].strip()
            if not stripped.isdigit() and len(stripped) > 2:
                block["is_heading"] = True
                block["block_type"] = "heading"

        results.append(block)
        prev_line = line

    return results


def group_into_paragraphs(blocks, y_tolerance=10):
    """Group blocks into paragraphs.

    A paragraph is a sequence of lines with close X1 coordinates
    (with or without a first-line indent) and a small vertical gap.

    Args:
        blocks: list[dict] from analyze_layout().
        y_tolerance: maximum vertical gap between lines of one paragraph (px).

    Returns:
        list[dict] — paragraphs:
            {
                "text": str,          # joined text with \n between lines
                "is_heading": bool,
                "alignment": str,
                "blocks": [blocks],   # source blocks
            }
    """
    if not blocks:
        return []

    paragraphs = []
    current_para = [blocks[0]]
    prev_y2 = blocks[0]["y1"]  # use y1 as the reference

    for block in blocks[1:]:
        y_gap = block["y1"] - prev_y2

        # Check whether a new paragraph starts here
        new_paragraph = False

        if y_gap > y_tolerance * 3:
            # Large vertical gap — new paragraph
            new_paragraph = True
        elif block.get("is_heading") and not current_para[-1].get("is_heading"):
            # Transition to a heading
            new_paragraph = True
        elif block.get("is_indent") and not current_para[-1].get("is_indent"):
            # A first-line indent continues the paragraph, but check the gap
            if y_gap > y_tolerance:
                new_paragraph = False  # first-line indent — same paragraph

        if new_paragraph:
            paragraphs.append(_build_paragraph(current_para))
            current_para = [block]
        else:
            current_para.append(block)

        prev_y2 = block["y1"]

    if current_para:
        paragraphs.append(_build_paragraph(current_para))

    return paragraphs


def _build_paragraph(blocks):
    """Build a paragraph object from a list of blocks."""
    text_lines = [b["text"] for b in blocks]
    text = "\n".join(text_lines)

    # Determine the alignment (majority of the lines)
    alignments = [b.get("alignment", "left") for b in blocks]
    alignment = max(set(alignments), key=alignments.count) if alignments else "left"

    is_heading = any(b.get("is_heading") for b in blocks)

    return {
        "text": text,
        "is_heading": is_heading,
        "alignment": alignment,
        "blocks": blocks,
    }


def detect_table_captions(blocks, table_regions):
    """Find table captions (text before/after a table).

    Args:
        blocks: list[dict] from analyze_layout().
        table_regions: list[dict] with the keys "y1", "y2" (table Y bounds).

    Returns:
        dict[table_region, caption_text] — captions of the tables.
    """
    captions = {}

    for region in table_regions:
        y1 = region["y1"]
        y2 = region["y2"]

        # Look for text right before the table (within 30px)
        before = [
            b for b in blocks
            if b["y1"] < y1 and (y1 - b["y1"]) < 30
        ]
        if before:
            captions[region] = before[-1]["text"]
            continue

        # Look for text right after the table
        after = [
            b for b in blocks
            if b["y1"] > y2 and (b["y1"] - y2) < 30
        ]
        if after:
            captions[region] = after[0]["text"]

    return captions
