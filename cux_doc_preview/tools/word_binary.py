"""Text of old Word files (Word 97-2003 ``.doc``), read without any external program.

Used for the preview when the server has no LibreOffice: the result is the text
of the main document in paragraphs and tables, without formatting, pictures,
headers or footers. Formats: [MS-CFB] (the compound file that holds the
streams) and [MS-DOC] (the Word streams).
"""
import struct

CFB_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_FREESECT = 0xFFFFFFFF
_ENDOFCHAIN = 0xFFFFFFFE
_NOSTREAM = 0xFFFFFFFF
_WORD_IDENT = 0xA5EC
_NFIB_WORD97 = 0x00C1
# FibRgFcLcb97 pair indexes
_FC_PLCF_BTE_PAPX = 13
_FC_CLX = 33
# paragraph sprms (MS-DOC 2.6.2)
_SPRM_P_JC80 = 0x2403
_SPRM_P_JC = 0x2461
_SPRM_P_IN_TABLE = 0x2416
_SPRM_P_TTP = 0x2417
_SPRM_P_ITAP = 0x6649
_SPRM_P_INNER_TTP = 0x244C
_SPRM_T_DEF_TABLE = 0xD608
_SPRM_P_CHG_TABS = 0xC615
_ALIGNMENTS = {1: "center", 2: "right", 3: "justify", 4: "justify", 5: "justify"}

# the preview stops after this many characters of text
MAX_CHARS = 500_000
PICTURE = "￼"


class WordBinaryError(ValueError):
    """The file is not a Word 97-2003 document this reader understands."""


class WordBinaryEncrypted(WordBinaryError):
    """The document is protected by a password."""


def _u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


class CompoundFile:
    """Read-only access to the streams of an OLE compound file ([MS-CFB])."""

    def __init__(self, data):
        if len(data) < 512 or data[:8] != CFB_SIGNATURE:
            raise WordBinaryError("not a compound file")
        self.data = data
        self.sector_size = 1 << _u16(data, 0x1E)
        self.mini_sector_size = 1 << _u16(data, 0x20)
        if self.sector_size not in (512, 4096) or self.mini_sector_size != 64:
            raise WordBinaryError("unexpected sector sizes")
        self.mini_cutoff = _u32(data, 0x38)
        # FAT: listed by the DIFAT (109 entries in the header, then DIFAT sectors)
        difat = [_u32(data, 0x4C + 4 * i) for i in range(109)]
        sector, seen = _u32(data, 0x44), set()
        per_sector = self.sector_size // 4 - 1
        while sector not in (_ENDOFCHAIN, _FREESECT) and sector not in seen:
            seen.add(sector)
            raw = self._sector(sector)
            difat.extend(_u32(raw, 4 * i) for i in range(per_sector))
            sector = _u32(raw, 4 * per_sector)
        fat_bytes = b"".join(self._sector(s) for s in difat if s < _ENDOFCHAIN - 4)
        self.fat = list(struct.unpack(f"<{len(fat_bytes) // 4}I", fat_bytes))
        directory = self._read_chain(_u32(data, 0x30), self.fat)
        self.entries = []
        for offset in range(0, len(directory) - 127, 128):
            name_size = _u16(directory, offset + 64)
            kind = directory[offset + 66]
            if kind not in (1, 2, 5) or not 2 <= name_size <= 64:
                continue
            name = directory[offset:offset + name_size - 2].decode("utf-16-le", "replace")
            start = _u32(directory, offset + 116)
            size = _u32(directory, offset + 120)
            if self.sector_size == 4096:
                size |= _u32(directory, offset + 124) << 32
            self.entries.append((name, kind, start, size))
        root = next((e for e in self.entries if e[1] == 5), None)
        if not root:
            raise WordBinaryError("no root entry")
        minifat_bytes = self._read_chain(_u32(data, 0x3C), self.fat)
        self.minifat = list(struct.unpack(f"<{len(minifat_bytes) // 4}I", minifat_bytes))
        self.ministream = self._read_chain(root[2], self.fat)[:root[3]]

    def _sector(self, sector):
        offset = (sector + 1) * self.sector_size
        if offset + self.sector_size > len(self.data):
            # last sector of a truncated file: pad it
            return self.data[offset:offset + self.sector_size].ljust(self.sector_size, b"\0")
        return self.data[offset:offset + self.sector_size]

    def _chain(self, start, table):
        sector, seen = start, set()
        while sector < len(table) and sector not in seen:
            seen.add(sector)
            yield sector
            sector = table[sector]

    def _read_chain(self, start, table):
        if start in (_ENDOFCHAIN, _FREESECT, _NOSTREAM):
            return b""
        return b"".join(self._sector(s) for s in self._chain(start, table))

    def stream(self, name):
        """Content of the stream ``name`` (case-insensitive), or None."""
        name = name.lower()
        entry = next((e for e in self.entries if e[1] == 2 and e[0].lower() == name), None)
        if not entry:
            return None
        _name, _kind, start, size = entry
        if size < self.mini_cutoff:
            size_ = self.mini_sector_size
            data = b"".join(
                self.ministream[s * size_:(s + 1) * size_] for s in self._chain(start, self.minifat)
            )
        else:
            data = self._read_chain(start, self.fat)
        return data[:size]


def _sprms(grpprl):
    """Yield (sprm, operand) of a list of property modifiers."""
    pos, end = 0, len(grpprl)
    while pos + 2 <= end:
        sprm = _u16(grpprl, pos)
        pos += 2
        spra = sprm >> 13
        if spra in (0, 1):
            size = 1
        elif spra in (2, 4, 5):
            size = 2
        elif spra == 3:
            size = 4
        elif spra == 7:
            size = 3
        elif pos >= end:
            return
        elif sprm == _SPRM_T_DEF_TABLE and pos + 2 <= end:
            size = 2 + _u16(grpprl, pos) - 1
        elif sprm == _SPRM_P_CHG_TABS and grpprl[pos] == 255 and pos + 2 <= end:
            deleted = grpprl[pos + 1]
            added_at = pos + 2 + 4 * deleted
            added = grpprl[added_at] if added_at < end else 0
            size = 2 + 4 * deleted + 1 + 3 * added
        else:
            size = 1 + grpprl[pos]
        yield sprm, grpprl[pos:pos + size]
        pos += size


def _paragraph_runs(word, table, fc_bte, lcb_bte):
    """Paragraph properties by position in the WordDocument stream.

    :return: sorted list of (fc_start, fc_end, properties)
    """
    runs = []
    if lcb_bte < 12 or fc_bte + lcb_bte > len(table):
        return runs
    count = (lcb_bte - 4) // 8
    for i in range(count):
        pn = _u32(table, fc_bte + 4 * (count + 1) + 4 * i) & 0x3FFFFF
        page = word[pn * 512:(pn + 1) * 512]
        if len(page) < 512:
            continue
        crun = page[511]
        for j in range(crun):
            fc_start, fc_end = _u32(page, 4 * j), _u32(page, 4 * (j + 1))
            properties = {}
            b_offset = page[4 * (crun + 1) + 13 * j] * 2
            if b_offset:
                cb = page[b_offset]
                if cb:
                    grpprl = page[b_offset + 1:b_offset + 2 * cb]
                else:
                    grpprl = page[b_offset + 2:b_offset + 2 + 2 * page[b_offset + 1]]
                if len(grpprl) >= 2:
                    properties["istd"] = _u16(grpprl, 0)
                    for sprm, operand in _sprms(grpprl[2:]):
                        if not operand:
                            continue
                        if sprm == _SPRM_P_IN_TABLE:
                            properties["in_table"] = bool(operand[0])
                        elif sprm == _SPRM_P_TTP:
                            properties["ttp"] = bool(operand[0])
                        elif sprm == _SPRM_P_INNER_TTP:
                            properties["inner_ttp"] = bool(operand[0])
                        elif sprm == _SPRM_P_ITAP and len(operand) == 4:
                            properties["itap"] = _u32(operand, 0)
                        elif sprm in (_SPRM_P_JC80, _SPRM_P_JC):
                            properties["align"] = _ALIGNMENTS.get(operand[0])
            runs.append((fc_start, fc_end, properties))
    runs.sort(key=lambda run: run[0])
    return runs


def _pieces(word, table, fc_clx, lcb_clx):
    """Text pieces of the document: list of (cp_start, cp_end, fc, compressed)."""
    clx = table[fc_clx:fc_clx + lcb_clx]
    pos = 0
    while pos < len(clx) and clx[pos] == 0x01:
        pos += 3 + struct.unpack_from("<h", clx, pos + 1)[0]
    if pos + 5 > len(clx) or clx[pos] != 0x02:
        raise WordBinaryError("no piece table")
    lcb = _u32(clx, pos + 1)
    plc = clx[pos + 5:pos + 5 + lcb]
    count = (lcb - 4) // 12
    if count <= 0:
        raise WordBinaryError("empty piece table")
    cps = struct.unpack_from(f"<{count + 1}I", plc, 0)
    pieces = []
    for i in range(count):
        fc_raw = _u32(plc, 4 * (count + 1) + 8 * i + 2)
        compressed = bool(fc_raw & 0x40000000)
        fc = fc_raw & 0x3FFFFFFF
        if compressed:
            fc //= 2
        pieces.append((cps[i], cps[i + 1], fc, compressed))
    return pieces


def _text(word, pieces, ccp_text):
    """Characters of the main document, with the file position of each piece."""
    chunks = []
    for cp_start, cp_end, fc, compressed in pieces:
        if cp_start >= ccp_text:
            break
        cp_end = min(cp_end, ccp_text, cp_start + MAX_CHARS)
        length = cp_end - cp_start
        if compressed:
            chunk = word[fc:fc + length].decode("cp1252", "replace")
        else:
            chunk = word[fc:fc + 2 * length].decode("utf-16-le", "replace")
        chunks.append(chunk)
    return "".join(chunks)


def _fc_of_cp(pieces, cp):
    for cp_start, cp_end, fc, compressed in pieces:
        if cp_start <= cp < cp_end:
            return fc + (cp - cp_start) * (1 if compressed else 2)
    return None


def _properties_at(runs, fc):
    if fc is None:
        return {}
    low, high = 0, len(runs)
    while low < high:
        middle = (low + high) // 2
        if runs[middle][1] <= fc:
            low = middle + 1
        else:
            high = middle
    if low < len(runs) and runs[low][0] <= fc < runs[low][1]:
        return runs[low][2]
    return {}


def _clean(text):
    """Visible text of a paragraph, with field codes dropped (results kept)."""
    out, fields = [], []
    for char in text:
        if char == "\x13":
            fields.append("code")
        elif char == "\x14":
            if fields:
                fields[-1] = "result"
        elif char == "\x15":
            if fields:
                fields.pop()
        elif "code" in fields:
            continue
        elif char in "\x01\x08":
            out.append(PICTURE)
        elif char in "\x0b\x0e":
            out.append("\n")
        elif char == "\x1e":
            out.append("‑")
        elif char == "\t" or char >= " ":
            out.append(char)
    return "".join(out)


def extract_doc(data):
    """Read the text of a Word 97-2003 document.

    :param bytes data: content of the .doc file
    :return: dict with ``blocks`` (list of ``{"type": "paragraph", "text",
        "heading", "align"}``, ``{"type": "table", "rows": [[cell text]]}`` and
        ``{"type": "page_break"}``) and ``truncated``
    :raise WordBinaryEncrypted: the document is protected by a password
    :raise WordBinaryError: the file is not a document this reader understands
    """
    cfb = CompoundFile(data)
    word = cfb.stream("WordDocument")
    if not word or len(word) < 0x1AA:
        raise WordBinaryError("no WordDocument stream")
    if _u16(word, 0) != _WORD_IDENT:
        raise WordBinaryError("not a Word document")
    if _u16(word, 2) < _NFIB_WORD97:
        raise WordBinaryError("Word 6/95 documents are not supported")
    flags = _u16(word, 0x0A)
    if flags & 0x0100:
        raise WordBinaryEncrypted("encrypted document")
    table = cfb.stream("1Table" if flags & 0x0200 else "0Table")
    if not table:
        raise WordBinaryError("no table stream")
    csw = _u16(word, 32)
    rg_lw = 34 + 2 * csw + 2
    cslw = _u16(word, rg_lw - 2)
    ccp_text = _u32(word, rg_lw + 12)
    rg_fc_lcb = rg_lw + 4 * cslw + 2

    def pair(index):
        return _u32(word, rg_fc_lcb + 8 * index), _u32(word, rg_fc_lcb + 8 * index + 4)

    pieces = _pieces(word, table, *pair(_FC_CLX))
    runs = _paragraph_runs(word, table, *pair(_FC_PLCF_BTE_PAPX))
    text = _text(word, pieces, ccp_text)
    truncated = len(text) >= MAX_CHARS or ccp_text > MAX_CHARS

    blocks, rows, row, cell_lines = [], [], [], []

    def flush_table():
        nonlocal rows, row, cell_lines
        if cell_lines:
            row.append("\n".join(cell_lines))
        if row:
            rows.append(row)
        if rows:
            width = max(len(r) for r in rows)
            blocks.append({"type": "table", "rows": [r + [""] * (width - len(r)) for r in rows]})
        rows, row, cell_lines = [], [], []

    start = 0
    for cp, char in enumerate(text):
        if char not in "\r\x07\x0c":
            continue
        content = _clean(text[start:cp])
        start = cp + 1
        if char == "\x0c":
            # page or section break inside a paragraph: keep what comes before
            if content and not rows and not row and not cell_lines:
                blocks.append({"type": "paragraph", "text": content})
            elif content:
                cell_lines.append(content)
            if not (rows or row or cell_lines):
                blocks.append({"type": "page_break"})
            continue
        properties = _properties_at(runs, _fc_of_cp(pieces, cp))
        in_table = char == "\x07" or properties.get("in_table") or properties.get("itap", 0) > 0
        if in_table:
            if char == "\x07" and properties.get("ttp"):
                # end of a row
                if cell_lines:
                    row.append("\n".join(cell_lines))
                rows.append(row)
                row, cell_lines = [], []
            elif char == "\x07":
                cell_lines.append(content)
                row.append("\n".join(line for line in cell_lines))
                cell_lines = []
            elif not properties.get("inner_ttp"):
                cell_lines.append(content)
            continue
        if rows or row or cell_lines:
            flush_table()
        block = {"type": "paragraph", "text": content}
        istd = properties.get("istd", 0)
        if 1 <= istd <= 9:
            block["heading"] = istd
        if properties.get("align"):
            block["align"] = properties["align"]
        blocks.append(block)
    if start < len(text):
        tail = _clean(text[start:])
        if tail:
            if rows or row or cell_lines:
                cell_lines.append(tail)
            else:
                blocks.append({"type": "paragraph", "text": tail})
    if rows or row or cell_lines:
        flush_table()
    if not runs:
        # without paragraph properties the row ends are not known: an empty
        # cell mark right after a cell mark is taken as the end of the row
        blocks = [_split_rows(block) if block["type"] == "table" else block for block in blocks]
    while blocks and blocks[-1]["type"] == "paragraph" and not blocks[-1]["text"].strip():
        blocks.pop()
    return {"blocks": blocks, "truncated": truncated}


def _split_rows(block):
    cells = [cell for row in block["rows"] for cell in row]
    rows, row = [], []
    for cell in cells:
        if cell == "" and row:
            rows.append(row)
            row = []
        else:
            row.append(cell)
    if row:
        rows.append(row)
    width = max((len(r) for r in rows), default=0)
    return {"type": "table", "rows": [r + [""] * (width - len(r)) for r in rows]}
