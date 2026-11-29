"""Page layout analysis: paragraphs, first-line indents, alignment."""


def filter_lines_in_tables(lines, table_bboxes, margin=5):
    """Drop the text lines that belong to a detected table.

    Table detection and OCR both read the whole page, so without this filter
    every table also reaches the document body as interleaved garbage lines.
    A line is considered part of a table when the center of its box falls
    inside the table borders, with a small tolerance for lines that touch a
    border.

    Args:
        lines: list[dict] from ocr_engine.detect_lines(); "y2" is optional
            and falls back to "y1" when a line carries no bottom boundary.
        table_bboxes: list[dict] with the keys "x1", "y1", "x2", "y2" —
            the bbox entries of table_extractor.detect_tables().
        margin: pixels of tolerance added on every side of the table box.

    Returns:
        list[dict] — the body lines only, in the input order.
    """
    boxes = [b for b in table_bboxes if b]
    if not boxes:
        return list(lines)

    kept = []
    for line in lines:
        y1 = line["y1"]
        y2 = line.get("y2", y1)
        cy = (y1 + y2) / 2.0
        cx = (line["x1"] + line["x2"]) / 2.0

        inside = False
        for bbox in boxes:
            if (bbox["x1"] - margin <= cx <= bbox["x2"] + margin and
                    bbox["y1"] - margin <= cy <= bbox["y2"] + margin):
                inside = True
                break

        if not inside:
            kept.append(line)

    return kept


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
        y_tolerance: fallback gap threshold in pixels, used directly when the
            page has fewer than two line gaps to measure; otherwise the page's
            own typical gap decides.

    Returns:
        list[dict] — paragraphs:
            {
                "text": str,          # joined text, one space between source lines
                "is_heading": bool,
                "alignment": str,
                "blocks": [blocks],   # source blocks
            }
    """
    if not blocks:
        return []

    # Line spacing scales with the rendering DPI, so the paragraph threshold is
    # derived from the page's own line gaps: a paragraph break is a gap clearly
    # larger than the typical gap between lines, not a fixed number of pixels.
    # With fewer than two gaps there is no typical gap to measure, so the
    # absolute y_tolerance rule is used as the fallback.
    gaps = [blocks[i]["y1"] - blocks[i - 1]["y1"] for i in range(1, len(blocks))]
    if len(gaps) >= 2:
        ordered = sorted(gaps)
        median_gap = ordered[len(ordered) // 2]
        max_gap = max(y_tolerance * 3, median_gap * 1.6)
    else:
        max_gap = y_tolerance * 3

    paragraphs = []
    current_para = [blocks[0]]
    prev_y2 = blocks[0]["y1"]  # use y1 as the reference

    for block in blocks[1:]:
        y_gap = block["y1"] - prev_y2

        # Check whether a new paragraph starts here
        new_paragraph = False

        if y_gap > max_gap:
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
    text = " ".join(text_lines)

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
