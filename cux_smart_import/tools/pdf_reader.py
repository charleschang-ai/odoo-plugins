"""Read the tables of a text PDF into rows of cells.

Only PDFs with a text layer are supported (printed from a program: ERP,
Word, Excel, a browser). Scanned documents have no text: they need OCR,
which is a later step (AI extraction).

How it works:

1. The content stream of every page is interpreted (text and path
   operators) to get each piece of text with its position, size and width,
   and the thin rectangles and lines that draw the table borders. PyPDF2 is
   only used to parse the file and decode the fonts: its own text extraction
   does not give reliable positions.
2. Pieces are grouped into lines (same baseline), then the lines that have
   several pieces form table blocks. The columns of a block are the x ranges
   covered by text, separated by empty vertical gutters, and cut by the
   vertical borders when the table has some.
3. A text line of a block that only continues a cell of the previous row (a
   description wrapped on two lines) is merged into that row. Lines outside
   the blocks (titles, "Customer: ...", notes) are one cell each.
"""

import io
import logging
import math
import re
from dataclasses import dataclass

_logger = logging.getLogger(__name__)

MAX_PAGES = 50
IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
GUTTER = 2.0  # minimal empty width between two columns, in points
_NUMBER_RE = re.compile(r"^[\s\-+(（$¥€£]*[\d][\d,.\s]*[%)）]?$")


@dataclass
class Piece:
    x0: float
    x1: float
    y: float
    size: float
    text: str


def mult(m, n):
    return (
        m[0] * n[0] + m[1] * n[2],
        m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2],
        m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4],
        m[4] * n[1] + m[5] * n[3] + n[5],
    )


def apply(m, x, y):
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


# ----------------------------------------------------------------------
# Fonts
# ----------------------------------------------------------------------

class _Font:
    """Decoding and glyph widths of a font resource."""

    def __init__(self, name, resources_owner):
        from PyPDF2._cmap import build_char_map  # noqa: PLC0415

        self.two_bytes = False
        self.encoding, self.map_dict = "charmap", {}
        self.widths, self.default_width = {}, 500.0
        try:
            _type, _space, self.encoding, self.map_dict, font = build_char_map(name, 200.0, resources_owner)
        except Exception:  # noqa: BLE001 (broken or unsupported font: keep the defaults)
            _logger.debug("PDF font %s can't be decoded", name, exc_info=True)
            return
        font = font.get_object() if hasattr(font, "get_object") else font
        if font.get("/Subtype") == "/Type0":
            self.two_bytes = True
            self._cid_widths(font)
        else:
            self._simple_widths(font)

    def _simple_widths(self, font):
        widths = font.get("/Widths")
        first = int(font.get("/FirstChar", 0) or 0)
        if widths:
            for index, width in enumerate(widths.get_object()):
                self.widths[first + index] = float(width)
            self.default_width = 0.0 if not self.widths else sum(self.widths.values()) / len(self.widths)

    def _cid_widths(self, font):
        descendants = font.get("/DescendantFonts")
        if not descendants:
            return
        descendant = descendants.get_object()[0].get_object()
        self.default_width = float(descendant.get("/DW", 1000))
        array = descendant.get("/W")
        if not array:
            return
        items = list(array.get_object())
        i = 0
        while i < len(items):
            first = int(items[i])
            nxt = items[i + 1].get_object() if hasattr(items[i + 1], "get_object") else items[i + 1]
            if isinstance(nxt, list):
                for offset, width in enumerate(nxt):
                    self.widths[first + offset] = float(width)
                i += 2
            else:
                last, width = int(items[i + 1]), float(items[i + 2])
                for code in range(first, last + 1):
                    self.widths[code] = width
                i += 3

    def decode(self, data):
        """``[(code, text)]`` of a string operand."""
        if isinstance(data, str):
            data = data.encode("latin-1", "replace")
        data = bytes(data)
        result = []
        if isinstance(self.encoding, dict):
            for byte in data:
                char = self.encoding.get(byte, chr(byte))
                result.append((byte, self.map_dict.get(char, char)))
            return result
        if self.two_bytes or self.encoding == "utf-16-be":
            for i in range(0, len(data) - 1, 2):
                code = data[i] * 256 + data[i + 1]
                char = chr(code)
                result.append((code, self.map_dict.get(char, char)))
            return result
        for byte in data:
            char = chr(byte)
            result.append((byte, self.map_dict.get(char, char)))
        return result

    def width(self, code):
        return self.widths.get(code, self.default_width) / 1000.0


# ----------------------------------------------------------------------
# Content stream interpreter
# ----------------------------------------------------------------------

class _Page:

    def __init__(self, reader):
        self.reader = reader
        self.pieces = []
        self.vrules = []  # (x, y0, y1)
        self.hrules = []  # (y, x0, x1)

    def run(self, owner, matrix=IDENTITY, depth=0):
        from PyPDF2.generic import ContentStream  # noqa: PLC0415

        if depth > 5:
            return
        try:
            if depth == 0:
                contents = owner.get_contents()
                if contents is None:
                    return
                stream = ContentStream(contents, self.reader, "bytes")
            else:
                stream = ContentStream(owner, self.reader, "bytes")
        except Exception:  # noqa: BLE001 (damaged stream: skip the page)
            _logger.debug("PDF content stream can't be read", exc_info=True)
            return
        resources = owner.get("/Resources")
        resources = resources.get_object() if resources is not None else {}
        fonts = {}
        ctm, stack = matrix, []
        tm = tlm = IDENTITY
        font, size = None, 0.0
        tc = tw = rise = 0.0
        tz, leading = 1.0, 0.0
        path = []  # rectangles and segments in device space
        point = None

        def show(data):
            nonlocal tm
            if font is None:
                return
            m = mult((1, 0, 0, 1, 0, rise), mult(tm, ctm))
            x0, y = apply(m, 0, 0)
            scale = math.hypot(m[2], m[3]) or 1.0
            text, advance = [], 0.0
            for code, char in font.decode(data):
                glyph = font.width(code) * size + tc
                if char == " " and not font.two_bytes:
                    glyph += tw
                advance += glyph * tz
                text.append(char)
            tm = mult((1, 0, 0, 1, advance, 0), tm)
            x1, _y1 = apply(mult((1, 0, 0, 1, 0, rise), mult(tm, ctm)), 0, 0)
            content = "".join(text)
            if content.strip():
                self.pieces.append(Piece(min(x0, x1), max(x0, x1), y, size * scale, content))

        for operands, op in stream.operations:
            try:
                if op == b"q":
                    stack.append(ctm)
                elif op == b"Q":
                    ctm = stack.pop() if stack else matrix
                elif op == b"cm":
                    ctm = mult(tuple(float(v) for v in operands), ctm)
                elif op == b"BT":
                    tm = tlm = IDENTITY
                elif op == b"Tf":
                    name = operands[0]
                    if name not in fonts:
                        fonts[name] = _Font(name, owner) if "/Font" in resources else None
                    font, size = fonts[name], float(operands[1])
                elif op in (b"Td", b"TD"):
                    tx, ty = float(operands[0]), float(operands[1])
                    if op == b"TD":
                        leading = -ty
                    tlm = mult((1, 0, 0, 1, tx, ty), tlm)
                    tm = tlm
                elif op == b"Tm":
                    tm = tlm = tuple(float(v) for v in operands)
                elif op == b"T*":
                    tlm = mult((1, 0, 0, 1, 0, -leading), tlm)
                    tm = tlm
                elif op == b"TL":
                    leading = float(operands[0])
                elif op == b"Tc":
                    tc = float(operands[0])
                elif op == b"Tw":
                    tw = float(operands[0])
                elif op == b"Tz":
                    tz = float(operands[0]) / 100.0
                elif op == b"Ts":
                    rise = float(operands[0])
                elif op == b"Tj":
                    show(operands[0])
                elif op == b"'":
                    tlm = mult((1, 0, 0, 1, 0, -leading), tlm)
                    tm = tlm
                    show(operands[0])
                elif op == b'"':
                    tw, tc = float(operands[0]), float(operands[1])
                    tlm = mult((1, 0, 0, 1, 0, -leading), tlm)
                    tm = tlm
                    show(operands[2])
                elif op == b"TJ":
                    for item in operands[0]:
                        if isinstance(item, (int, float)) or type(item).__name__ in ("FloatObject", "NumberObject"):
                            tm = mult((1, 0, 0, 1, -float(item) / 1000.0 * size * tz, 0), tm)
                        else:
                            show(item)
                elif op == b"re":
                    x, y, w, h = (float(v) for v in operands)
                    corners = [apply(ctm, x, y), apply(ctm, x + w, y + h)]
                    path.append(("rect", corners))
                elif op == b"m":
                    point = apply(ctm, float(operands[0]), float(operands[1]))
                elif op == b"l":
                    end = apply(ctm, float(operands[0]), float(operands[1]))
                    if point:
                        path.append(("line", [point, end]))
                    point = end
                elif op in (b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"S", b"s"):
                    self._paint(path, stroke=op in (b"S", b"s", b"B", b"B*", b"b", b"b*"))
                    path, point = [], None
                elif op == b"n":
                    path, point = [], None
                elif op == b"Do":
                    xobjects = resources.get("/XObject") if resources else None
                    xobject = xobjects.get_object().get(operands[0]) if xobjects else None
                    xobject = xobject.get_object() if xobject is not None else None
                    if xobject is not None and xobject.get("/Subtype") == "/Form":
                        form_matrix = tuple(float(v) for v in xobject.get("/Matrix", IDENTITY))
                        self.run(xobject, mult(form_matrix, ctm), depth + 1)
            except (ValueError, TypeError, IndexError, KeyError, ZeroDivisionError):
                continue

    def _paint(self, path, stroke):
        for kind, ((xa, ya), (xb, yb)) in path:
            x0, x1, y0, y1 = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
            width, height = x1 - x0, y1 - y0
            if kind == "line" or width <= 2.5 or height <= 2.5:
                if width <= 2.5 and height > 2:
                    self.vrules.append(((x0 + x1) / 2, y0, y1))
                elif height <= 2.5 and width > 2:
                    self.hrules.append(((y0 + y1) / 2, x0, x1))
            elif stroke:
                self.vrules += [(x0, y0, y1), (x1, y0, y1)]
                self.hrules += [(y0, x0, x1), (y1, x0, x1)]


# ----------------------------------------------------------------------
# Layout: lines, blocks, columns
# ----------------------------------------------------------------------

def _base_gap(pieces):
    """Usual distance between two letters of a word on a line.

    Programs that place every glyph separately (wkhtmltopdf, ...) leave
    letters slightly closer or farther than the font widths say: word breaks
    are measured from this base, not from zero."""
    gaps = sorted(b.x0 - a.x1 for a, b in zip(pieces, pieces[1:]))
    if not gaps:
        return 0.0
    return min(gaps[len(gaps) // 3], 0.0)


def _join(pieces, base=0.0):
    """Text of pieces on one line, with a space where words are apart."""
    text, last = "", None
    for piece in pieces:
        if last is not None:
            gap = piece.x0 - last.x1 - base
            size = max(piece.size, last.size)
            if gap > 1.5 * size:
                text += "　　"  # far apart: keep "label: value" pairs separated
            elif gap > 0.12 * size and not text.endswith(" ") and not piece.text.startswith(" "):
                text += " "
        text += piece.text
        last = piece
    return re.sub(r"[ \t]+", " ", text).strip()


def _dedupe(pieces):
    """Fake bold draws every glyph twice, a fraction of a point apart (a real
    double letter, "ll", is a whole glyph width apart)."""
    kept = []
    for piece in pieces:
        if any(
            other.text == piece.text
            and abs(other.y - piece.y) < 0.2 * piece.size
            and abs(other.x0 - piece.x0) < min(0.12 * piece.size, 0.4 * (other.x1 - other.x0))
            for other in kept[-4:]
        ):
            continue
        kept.append(piece)
    return kept


def _covering_vrules(vrules, line):
    y = line["y"] + line["size"] / 3
    xs = sorted(x for x, y0, y1 in vrules if y0 - 1 <= y <= y1 + 1)
    merged = []
    for x in xs:
        if not merged or x - merged[-1] > 2:
            merged.append(x)
    return merged


def _lines(pieces, vrules):
    pieces = sorted(pieces, key=lambda p: (-p.y, p.x0))
    lines = []
    for piece in pieces:
        if lines and abs(lines[-1]["y"] - piece.y) <= 0.45 * max(piece.size, lines[-1]["size"]):
            lines[-1]["pieces"].append(piece)
            lines[-1]["size"] = max(lines[-1]["size"], piece.size)
        else:
            lines.append({"y": piece.y, "size": piece.size, "pieces": [piece]})
    for line in lines:
        line["pieces"] = _dedupe(sorted(line["pieces"], key=lambda p: p.x0))
        line["base"] = _base_gap(line["pieces"])
        line["rules"] = _covering_vrules(vrules, line)
        line["chunks"] = _chunks(line)
    return lines


def _chunks(line):
    """Pieces less than a few spaces apart, and not cut by a border, are one
    chunk: the text of one cell."""
    chunks = []
    for piece in line["pieces"]:
        if chunks:
            last = chunks[-1][-1]
            gap = piece.x0 - last.x1 - line["base"]
            ruled = any(last.x0 < x < piece.x0 + 0.5 for x in line["rules"])
            if gap < 0.45 * piece.size and not ruled:
                chunks[-1].append(piece)
                continue
        chunks.append([piece])
    return chunks


def _same_columns(line, other):
    """Whether two lines of several chunks can be rows of one table: every
    chunk of the shorter line falls in a column of its own of the other one.

    The labels and values printed in columns above a table ("Quotation Date",
    "Expiration"... of the quotations of Odoo) do not follow the columns of
    the table: they are a block of their own. Titles and values of a column
    are often aligned differently (a title on the left, numbers on the
    right): columns are compared by their place, not by their edges.
    """
    if len(line["rules"]) >= 4 and len(other["rules"]) >= 4:
        return True  # the same grid of borders
    small, large = sorted((line, other), key=lambda item: len(item["chunks"]))
    spans = [(chunk[0].x0, chunk[-1].x1) for chunk in large["chunks"]]
    centers = [(chunk[0].x0 + chunk[-1].x1) / 2 for chunk in small["chunks"]]

    def separate(slot_of):
        slots = [slot_of(center) for center in centers]
        return len(set(slots)) == len(slots)

    def by_left(center):
        # the column starts where its text starts
        return max((i for i, (x0, _x1) in enumerate(spans) if x0 <= center + 1), default=0)

    def by_right(center):
        # the column ends where its text ends
        return min((i for i, (_x0, x1) in enumerate(spans) if center - 1 <= x1), default=len(spans) - 1)

    return separate(by_left) or separate(by_right)


def _blocks(lines):
    """Consecutive lines forming a table: several chunks, or cut by borders."""
    blocks, current = [], []
    last_multi = None
    for index, line in enumerate(lines):
        multi = len(line["chunks"]) >= 3 or len(line["rules"]) >= 4
        if multi:
            if current and last_multi is not None and not _same_columns(lines[last_multi], line):
                # other columns: another table starts here
                if len(current) >= 2:
                    blocks.append(current)
                current = []
            current.append(index)
            last_multi = index
        elif current and index + 1 < len(lines) and len(lines[index + 1]["chunks"]) >= 3 \
                and lines[index - 1]["y"] - line["y"] < 2.2 * line["size"]:
            current.append(index)  # a wrapped cell between two table lines
        else:
            if len(current) >= 2:
                blocks.append(current)
            current = []
            last_multi = None
    if len(current) >= 2:
        blocks.append(current)
    return blocks


def _columns(lines, block):
    """Column boundaries (list of (x0, x1)) of a block.

    A table with borders: the borders. Otherwise the x ranges covered by
    text, where a range without any text of the first line (the header)
    belongs to the column on its left: numbers right-aligned under a
    left-aligned title.
    """
    ruled = [lines[i] for i in block if len(lines[i]["rules"]) >= 3]
    if len(ruled) >= len(block) / 2:
        xs = []
        for x in sorted(x for line in ruled for x in line["rules"]):
            if not xs or x - xs[-1] > 2:
                xs.append(x)
        return [(a, b) for a, b in zip(xs, xs[1:]) if b - a > 3]
    widest = max(len(lines[i]["chunks"]) for i in block)
    profile_lines = [lines[i] for i in block if len(lines[i]["chunks"]) >= max(2, 0.6 * widest)]
    spans = sorted((chunk[0].x0, chunk[-1].x1) for line in profile_lines for chunk in line["chunks"])
    columns = []
    for x0, x1 in spans:
        if columns and x0 <= columns[-1][1] + GUTTER:
            columns[-1][1] = max(columns[-1][1], x1)
        else:
            columns.append([x0, x1])
    header = lines[block[0]]
    if len(header["chunks"]) >= 0.6 * widest and len(columns) > len(header["chunks"]):
        def covered(column, line):
            return any(c[0].x0 <= column[1] and c[-1].x1 >= column[0] for c in line["chunks"])

        titled = [covered(column, header) for column in columns]
        # a column with a title and nothing below it: its values are in the
        # next range (numbers right-aligned under a left-aligned title)
        data = [any(covered(column, line) for line in profile_lines if line is not header) for column in columns]
        merged, mergeable = [], False
        for column, has_title, has_data in zip(columns, titled, data):
            if merged and not has_title and mergeable:
                merged[-1][1] = column[1]
                mergeable = False
            else:
                merged.append(list(column))
                mergeable = has_title and not has_data
        columns = merged
    return [tuple(c) for c in columns]


def _column_of(columns, chunk):
    x0, x1 = chunk[0].x0, chunk[-1].x1
    for index, (c0, c1) in enumerate(columns):
        if c0 - 1 <= x0 < c1 - 0.5:
            return index
    center = (x0 + x1) / 2
    return min(range(len(columns)), key=lambda i: min(abs(columns[i][0] - center), abs(columns[i][1] - center)))


def looks_like_number(text):
    return bool(_NUMBER_RE.match(text or ""))


def _block_rows(lines, block, hrules):
    columns = _columns(lines, block)
    if not columns:
        return [[_join(lines[i]["pieces"], lines[i]["base"])] for i in block]
    top = lines[block[0]]["y"] + lines[block[0]]["size"]
    bottom = lines[block[-1]]["y"] - lines[block[-1]]["size"]
    ys = []
    for y in sorted((y for y, _x0, _x1 in hrules if bottom <= y <= top), reverse=True):
        if not ys or ys[-1] - y > 2:
            ys.append(y)
    # a grid: a border between most rows; lines between two borders are one
    # row. The line under the titles and the one above the totals are not a
    # grid: only the borders between the first and the last line count.
    first_y, last_y = lines[block[0]]["y"], lines[block[-1]]["y"]
    inside = [y for y in ys if last_y < y < first_y]
    grid = len(ys) >= len(block) / 2 and len(inside) >= max(2, (len(block) - 1) / 2)

    def band(y):
        above = [v for v in ys if v >= y]
        return min(above) if above else None

    def merge(target, texts):
        for col, text in enumerate(texts):
            if text:
                target[col] = f"{target[col]} {text}".strip() if target[col] else text

    # rows: [texts, y, fragment]
    rows, bands = [], []
    for position, index in enumerate(block):
        line = lines[index]
        cells = [[] for _ in columns]
        for chunk in line["chunks"]:
            cells[_column_of(columns, chunk)] += chunk
        texts = [_join(c, line["base"]) for c in cells]
        line_band = band(line["y"]) if grid else None
        if grid and rows and bands[-1] == line_band:
            merge(rows[-1][0], texts)
            continue
        filled = [t for t in texts if t]
        # a piece of a wrapped cell: few cells, no number (not the header)
        fragment = (
            not grid
            and position > 0
            and len(filled) <= max(1, len(columns) // 3)
            and len(line["chunks"]) <= max(1, len(columns) // 3)
            and not any(looks_like_number(t) for t in filled)
        )
        rows.append([texts, line["y"], fragment])
        bands.append(line_band)
    # a wrapped cell is merged into the closest row: cells vertically centred
    # put the first line of a long description above the rest of its row
    result = []
    for index, (texts, y, fragment) in enumerate(rows):
        if not fragment:
            result.append([texts, y])
            continue
        before = result[-1] if len(result) > 1 else None  # never into the header
        after = next((r for r in rows[index + 1:] if not r[2]), None)
        if after is not None and (before is None or abs(after[1] - y) < abs(before[1] - y)):
            # prepend to the next real row
            for col, text in enumerate(texts):
                if text:
                    after[0][col] = f"{text} {after[0][col]}".strip() if after[0][col] else text
        elif before is not None:
            merge(before[0], texts)
        else:
            result.append([texts, y])
    return [texts for texts, _y in result]


def _page_rows(page):
    lines = _lines(page.pieces, page.vrules)
    blocks = _blocks(lines)
    in_block = {index: block for block in blocks for index in block}
    rows, done = [], set()
    for index, line in enumerate(lines):
        if index in done:
            continue
        block = in_block.get(index)
        if block:
            rows += _block_rows(lines, block, page.hrules)
            done.update(block)
        else:
            rows.append([_join(line["pieces"], line["base"])])
    return rows


def read_pdf(content, max_rows, max_columns):
    """Rows of cells of all the pages, and whether text was found."""
    from PyPDF2 import PdfReader  # noqa: PLC0415

    reader = PdfReader(io.BytesIO(content), strict=False)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:  # noqa: BLE001
            raise ValueError("encrypted") from e
    rows, has_text = [], False
    for page_object in list(reader.pages)[:MAX_PAGES]:
        page = _Page(reader)
        page.run(page_object)
        has_text = has_text or bool(page.pieces)
        page_rows = _page_rows(page)
        if rows and page_rows:
            rows.append([])  # page break
        rows += page_rows
        if len(rows) >= max_rows:
            break
    width = min(max((len(row) for row in rows), default=0), max_columns)
    rows = [(row + [""] * width)[:width] for row in rows[:max_rows]]
    return rows, has_text, len(reader.pages)
