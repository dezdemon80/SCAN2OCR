"""Page layout analysis: paragraphs, first-line indents, alignment."""

import re

# A paragraph holding nothing but a list marker ("2", "3)", "2.1") is an orphan:
# the detector boxed the marker as its own record, the marker sits on the same
# baseline as the item text but at a different x, and the paragraph walk then
# broke it away. Measured on the samples: 8 such paragraphs in the presentment
# document and 4 in the contract, each one a bare digit on its own line.
_MARKER_ONLY = re.compile(r"^\d{1,3}[.)]?$|^\d{1,2}(?:\.\d{1,2}){1,3}[.)]?$")


def is_marker_only_text(text):
    """Return True when a text is nothing but a list marker.

    Args:
        text: str — paragraph text as built by _build_paragraph().

    Returns:
        bool — True for "7", "7.", "7)", "2.1", "12.3.4" and similar; False
        for anything carrying a word.
    """
    return bool(_MARKER_ONLY.match(text.strip()))


def merge_orphan_marker_paragraphs(paragraphs):
    """Attach marker-only paragraphs to the paragraph that follows them.

    A marker introduces the item below it, so it is prepended to the next
    paragraph instead of standing alone. Markers at the very end of a page
    have nothing to introduce and are appended to the last paragraph instead.

    Args:
        paragraphs: list[dict] as returned by group_into_paragraphs().

    Returns:
        list[dict] — the same paragraphs with the marker-only ones folded in.
    """
    merged = []
    pending = []

    for para in paragraphs:
        if is_marker_only_text(para.get("text", "")):
            pending.append(para)
            continue

        if pending:
            prefix = " ".join(p["text"].strip() for p in pending)
            para = dict(para)
            para["text"] = prefix + " " + para.get("text", "")
            para["blocks"] = ([b for p in pending for b in p.get("blocks", [])]
                              + list(para.get("blocks", [])))
            pending = []

        merged.append(para)

    if pending:
        suffix = " ".join(p["text"].strip() for p in pending)
        marker_blocks = [b for p in pending for b in p.get("blocks", [])]
        if merged:
            last = dict(merged[-1])
            last["text"] = last.get("text", "") + " " + suffix
            last["blocks"] = list(last.get("blocks", [])) + marker_blocks
            merged[-1] = last
        else:
            merged.extend(pending)

    return merged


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


def _merge_x_clusters(blocks):
    """Merge the x-intervals of the blocks into disjoint clusters.

    Args:
        blocks: list[dict] carrying the keys "x1" and "x2".

    Returns:
        list[list[int|float]] — the merged intervals [x_start, x_end],
        sorted left to right. Intervals that overlap or touch are merged,
        so a full-width line that spans a gutter collapses the two
        neighbouring columns into a single cluster.
    """
    intervals = sorted((b["x1"], b["x2"]) for b in blocks)

    clusters = []
    for x1, x2 in intervals:
        if clusters and x1 <= clusters[-1][1]:
            clusters[-1][1] = max(clusters[-1][1], x2)
        else:
            clusters.append([x1, x2])

    return clusters


def column_gutters(blocks, min_gutter):
    """Report the x positions of the vertical gutters between column clusters.

    The x-intervals of the blocks are merged into disjoint clusters; every
    gap between two neighbouring clusters wider than min_gutter is a gutter,
    reported at the centre of the gap.

    Measured reason: on the scanned samples the line detector already emits
    the left and the right header column as separate records (for example
    x=410..1027 and x=1335..2118 on the same baseline y~682), while the body
    lines are single full-width records (x=459..2227). A gutter is therefore
    only present in the header region, and a full-width body line removes it.

    Args:
        blocks: list[dict] carrying the keys "x1" and "x2".
        min_gutter: minimum width in pixels of a gap that counts as a gutter.

    Returns:
        list[float] — the centre x of every gutter, sorted left to right.
        Empty when the intervals form a single cluster.
    """
    clusters = _merge_x_clusters(blocks)

    gutters = []
    for prev, nxt in zip(clusters, clusters[1:]):
        if nxt[0] - prev[1] > min_gutter:
            gutters.append((prev[1] + nxt[0]) / 2.0)

    return gutters


def reorder_two_column_runs(blocks, min_gutter):
    """Reorder the blocks of a two-column region column by column.

    The blocks are walked in their incoming order and split into MAXIMAL
    RUNS: the longest stretch of at least two consecutive blocks whose x
    intervals split into two or more clusters separated by a gap wider
    than min_gutter. Each such run is reordered cluster by cluster, left
    to right, and the incoming (top-to-bottom) order is kept inside a
    cluster. Blocks outside a run keep their position, so a single-column
    page comes out in exactly the same order it went in.

    Measured reason: the grouping walk below consumed the blocks in y
    order, so a two-column header region produced "left1 right1 left2
    right2 ..." in one paragraph. The detector already separated the two
    header columns into separate records, so reordering them column by
    column restores the reading order.

    Args:
        blocks: list[dict] carrying the keys "x1" and "x2".
        min_gutter: minimum gutter width in pixels (see column_gutters).

    Returns:
        list[dict] — the same blocks, reordered inside two-column runs.
    """
    if len(blocks) < 2:
        return list(blocks)

    def is_multi_column(chunk):
        clusters = _merge_x_clusters(chunk)
        for prev, nxt in zip(clusters, clusters[1:]):
            if nxt[0] - prev[1] > min_gutter:
                return True
        return False

    reordered = []
    i = 0
    while i < len(blocks):
        if not is_multi_column(blocks[i:i + 2]):
            # No two-column structure starts here: keep the block as it is.
            reordered.append(blocks[i])
            i += 1
            continue

        # Grow the run while the whole stretch still splits into columns.
        j = i + 2
        while j < len(blocks) and is_multi_column(blocks[i:j + 1]):
            j += 1

        run = blocks[i:j]
        clusters = _merge_x_clusters(run)
        # Assign each block to the cluster that contains its x-interval.
        columns = [[] for _ in clusters]
        for block in run:
            for idx, (start, end) in enumerate(clusters):
                if start <= block["x1"] and block["x2"] <= end:
                    columns[idx].append(block)
                    break
        for column in columns:
            reordered.extend(column)

        i = j

    return reordered


def group_into_paragraphs(blocks, y_tolerance=10):
    """Group blocks into paragraphs.

    A paragraph is a sequence of lines with close X1 coordinates
    (with or without a first-line indent) and a small vertical gap.

    Before the grouping walk the blocks are passed through
    reorder_two_column_runs(): the detector gives the left and the right
    header column as separate records on the same baseline, and this walk
    consumed them in y order, which interleaved the two columns into one
    paragraph.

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

    # --- Two-column reading order ---------------------------------------
    # The detector emits the left and the right header column as separate
    # records on the same baseline, so the blocks of a two-column region must
    # be reordered column by column BEFORE the paragraph threshold is measured:
    # measuring the gaps first would see the columns alternating and would
    # split each column into extra paragraphs. The gutter threshold follows
    # the line height, exactly like the paragraph threshold follows the line
    # gap.
    # analyze_layout() does not emit a bottom coordinate, so the block height
    # is taken from "y2" when the caller supplies one, otherwise it is
    # approximated by the vertical gap between consecutive blocks, and when
    # even that is unavailable (a single block) the fallback is 30 pixels.
    heights = [b["y2"] - b["y1"] for b in blocks if b.get("y2") is not None]
    if not heights:
        heights = [blocks[i]["y1"] - blocks[i - 1]["y1"]
                   for i in range(1, len(blocks))]
    if heights:
        median_height = sorted(heights)[len(heights) // 2]
    else:
        median_height = 30
    min_gutter = max(30, 2 * median_height)

    blocks = reorder_two_column_runs(blocks, min_gutter)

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

    return merge_orphan_marker_paragraphs(paragraphs)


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
