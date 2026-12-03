"""Read spreadsheet files into rows of text, with the images of their cells.

Supported files: ``.xlsx`` (Excel, WPS, LibreOffice), ``.xls`` (values only),
``.csv``, and documents: ``.docx`` (Word, see ``docx_reader``) and text PDF
(see ``pdf_reader``). Cells are returned as the text a user would copy from
the sheet, so that the column matching of ``cux_excel_paste`` applies
unchanged to every kind of file.

An ``.xlsx`` file keeps its images in three different ways, all supported:

* floating pictures, anchored on a cell (``xl/drawings/drawing*.xml``);
* WPS "embedded in cell" pictures: the cell holds ``=DISPIMG("ID_...", 1)``
  and the picture is listed in ``xl/cellimages.xml``;
* Excel 365 "place in cell" pictures: the cell has a ``vm`` attribute that
  points to a rich value (``xl/metadata.xml``, ``xl/richData/*``).

The image bytes are only read on demand (:meth:`Book.image_data`), so that a
preview does not decode every picture of a large catalog.
"""

import csv
import datetime
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field

from lxml import etree

MAX_FILE_SIZE = 30 * 1024 * 1024
MAX_UNZIPPED_SIZE = 300 * 1024 * 1024
MAX_ZIP_MEMBERS = 20000
MAX_ROWS = 5000
MAX_COLUMNS = 60

EXTENSIONS = (".xlsx", ".xlsm", ".xls", ".csv", ".docx", ".pdf")
ERROR_VALUES = {
    "#VALUE!", "#NAME?", "#N/A", "#REF!", "#DIV/0!", "#NUM!", "#NULL!", "#SPILL!",
    "#CALC!", "#FIELD!", "#BLOCKED!", "#UNKNOWN!", "#CONNECT!", "#BUSY!", "#GETTING_DATA",
}

# default row height of Excel (15 points) in EMU, to place pictures that
# overlap two rows
DEFAULT_ROW_EMU = 190500

_DISPIMG_RE = re.compile(r"DISPIMG\(\s*\"([^\"]+)\"", re.IGNORECASE)
_CELL_REF_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)$")
_NUMBER_TEXT_RE = re.compile(r"^[\s\-+(]*[\d.,]+[\s)%]*$")

_XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


class SpreadsheetError(ValueError):
    """The file cannot be read.

    ``args[0]`` is a code (empty, too_large, unsupported, damaged, unreadable,
    scanned, encrypted) turned into a translated message by the caller,
    ``args[1]`` the details.
    """

    @property
    def code(self):
        return self.args[0] if self.args else "unreadable"

    @property
    def details(self):
        return self.args[1] if len(self.args) > 1 else ""


@dataclass
class ImageRef:
    col: int
    path: str
    kind: str  # floating / wps / excel


@dataclass
class Sheet:
    name: str
    rows: list
    # row index (0-based) -> [ImageRef] sorted by column
    images: dict = field(default_factory=dict)
    truncated: bool = False


@dataclass
class Book:
    sheets: list
    # codes of the warnings: xls_pictures (pictures of .xls files are not read)
    warnings: list = field(default_factory=list)
    _zip: object = None
    # spreadsheet / word / pdf
    kind: str = "spreadsheet"

    def image_data(self, ref):
        if not self._zip:
            return b""
        try:
            return self._zip.read(ref.path)
        except KeyError:
            return b""


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------

def read_file(content, filename):
    """Read a spreadsheet file.

    :param bytes content: the file
    :param str filename: used for the extension
    :rtype: Book
    :raises SpreadsheetError: unsupported, too large or broken file
    """
    # binary field values of Odoo are buffers, not bytes
    content = bytes(content) if content else b""
    if not content:
        raise SpreadsheetError("empty")
    if len(content) > MAX_FILE_SIZE:
        raise SpreadsheetError("too_large")
    name = (filename or "").lower()
    # the content decides, not the extension: renamed files are common
    if content[:4] == b"PK\x03\x04":
        zf = _open_zip(content)
        if "word/document.xml" in zf.namelist():
            return _read_docx(zf)
        return _read_xlsx(content, zf)
    if content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return _read_xls(content)
    if b"%PDF-" in content[:1024]:
        return _read_pdf(content)
    if name.endswith(".csv") or name.endswith(".txt"):
        return _read_csv(content)
    raise SpreadsheetError("unsupported")


def _open_zip(content):
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as e:
        raise SpreadsheetError("damaged") from e
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_MEMBERS or sum(info.file_size for info in infos) > MAX_UNZIPPED_SIZE:
        raise SpreadsheetError("too_large")
    return zf


def _read_docx(zf):
    from .docx_reader import read_docx  # noqa: PLC0415

    try:
        rows, cell_images = read_docx(zf, MAX_ROWS, MAX_COLUMNS)
    except (etree.XMLSyntaxError, KeyError, ValueError) as e:
        raise SpreadsheetError("unreadable", str(e)) from e
    images = {}
    for (row, col), paths in sorted(cell_images.items()):
        images.setdefault(row, []).extend(ImageRef(col=col, path=path, kind="word") for path in paths)
    return Book(sheets=[Sheet(name="Word", rows=_trim(rows), images=images)], _zip=zf, kind="word")


def _read_pdf(content):
    from .pdf_reader import read_pdf  # noqa: PLC0415

    try:
        rows, has_text, _pages = read_pdf(content, MAX_ROWS, MAX_COLUMNS)
    except ValueError as e:
        if str(e) == "encrypted":
            raise SpreadsheetError("encrypted") from e
        raise SpreadsheetError("unreadable", str(e)) from e
    except Exception as e:  # noqa: BLE001 (PyPDF2 raises many kinds of errors on broken files)
        raise SpreadsheetError("damaged", str(e)) from e
    if not has_text:
        raise SpreadsheetError("scanned")
    return Book(sheets=[Sheet(name="PDF", rows=_trim(rows))], kind="pdf")


# ----------------------------------------------------------------------
# Cell values as text
# ----------------------------------------------------------------------

def format_value(value, number_format=None):
    """The text of a cell, as displayed (without the number formatting)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time():
            return value.date().isoformat()
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, (int, float)):
        if number_format and "%" in number_format:
            return format_number(value * 100) + "%"
        return format_number(value)
    return str(value)


def format_number(value):
    if isinstance(value, int):
        return str(value)
    if value != value or value in (float("inf"), float("-inf")):  # NaN, inf
        return ""
    if float(value).is_integer() and abs(value) < 1e15:
        return str(int(value))
    # Excel keeps 15 significant digits: 0.1 + 0.2 is shown as 0.3
    return format(value, ".15g")


def _trim(rows):
    while rows and not any(cell.strip() for cell in rows[-1]):
        rows.pop()
    width = 0
    for row in rows:
        for col in range(len(row) - 1, -1, -1):
            if row[col].strip():
                width = max(width, col + 1)
                break
    return [(row + [""] * width)[:width] for row in rows]


# ----------------------------------------------------------------------
# CSV and XLS
# ----------------------------------------------------------------------

def _read_csv(content):
    text = None
    for encoding in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows, truncated = [], False
    for row in csv.reader(io.StringIO(text), dialect):
        if len(rows) >= MAX_ROWS:
            truncated = True
            break
        rows.append([cell for cell in row[:MAX_COLUMNS]])
    return Book(sheets=[Sheet(name="CSV", rows=_trim(rows), truncated=truncated)])


def _read_xls(content):
    import xlrd  # noqa: PLC0415

    try:
        book = xlrd.open_workbook(file_contents=content)
    except Exception as e:  # noqa: BLE001 (xlrd raises many kinds of errors)
        raise SpreadsheetError("unreadable", str(e)) from e
    sheets = []
    for xl_sheet in book.sheets():
        if getattr(xl_sheet, "visibility", 0):
            continue
        rows, truncated = [], xl_sheet.nrows > MAX_ROWS
        for r in range(min(xl_sheet.nrows, MAX_ROWS)):
            row = []
            for c in range(min(xl_sheet.ncols, MAX_COLUMNS)):
                cell = xl_sheet.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        row.append(format_value(xlrd.xldate_as_datetime(cell.value, book.datemode)))
                    except (ValueError, OverflowError):
                        row.append(format_number(cell.value))
                elif cell.ctype == xlrd.XL_CELL_NUMBER:
                    row.append(format_number(cell.value))
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    row.append(format_value(bool(cell.value)))
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                    row.append("")
                else:
                    row.append(str(cell.value))
            rows.append(row)
        sheets.append(Sheet(name=xl_sheet.name, rows=_trim(rows), truncated=truncated))
    return Book(
        sheets=sheets,
        warnings=["xls_pictures"],
    )


# ----------------------------------------------------------------------
# XLSX
# ----------------------------------------------------------------------

def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _attr(element, name):
    """Attribute by local name, whatever its namespace (r:id, r:embed)."""
    for key, value in element.attrib.items():
        if _local(key) == name:
            return value
    return None


def _children(element, name):
    return [child for child in element if _local(child.tag) == name]


def _child(element, name):
    for child in element:
        if _local(child.tag) == name:
            return child
    return None


def _descendants(element, name):
    return [el for el in element.iter() if _local(el.tag) == name]


def _cell_index(ref):
    """``"B3"`` -> ``(2, 1)`` (row, column), 0-based."""
    match = _CELL_REF_RE.match(ref or "")
    if not match:
        return None
    letters, digits = match.groups()
    col = 0
    for char in letters:
        col = col * 26 + (ord(char) - 64)
    return int(digits) - 1, col - 1


class _Package:
    """Parts of an OOXML package, with their relationships."""

    def __init__(self, zf):
        self.zf = zf
        self.names = set(zf.namelist())

    def xml(self, path):
        if path not in self.names:
            return None
        try:
            return etree.fromstring(self.zf.read(path), parser=_XML_PARSER)
        except etree.XMLSyntaxError:
            return None

    def rels(self, part):
        """``{rel id: (type, target path)}`` of a part."""
        folder, name = posixpath.split(part)
        root = self.xml(posixpath.join(folder, "_rels", name + ".rels"))
        result = {}
        if root is None:
            return result
        for rel in _children(root, "Relationship"):
            target = rel.get("Target") or ""
            if rel.get("TargetMode") == "External":
                continue
            if target.startswith("/"):
                path = target.lstrip("/")
            else:
                path = posixpath.normpath(posixpath.join(folder, target))
            result[rel.get("Id")] = (rel.get("Type") or "", path)
        return result


def _read_xlsx(content, zf):
    import openpyxl  # noqa: PLC0415

    if "xl/workbook.xml" not in zf.namelist():
        raise SpreadsheetError("unsupported")
    package = _Package(zf)
    sheet_parts = _sheet_parts(package)
    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 (openpyxl raises many kinds of errors)
        raise SpreadsheetError("unreadable", str(e)) from e

    warnings = []
    wps_images = _wps_cell_images(package)
    rich_images = _rich_value_images(package)
    sheets = []
    try:
        for worksheet in workbook.worksheets:
            if getattr(worksheet, "sheet_state", "visible") != "visible":
                continue
            part = sheet_parts.get(worksheet.title)
            rows, truncated = _xlsx_rows(worksheet)
            images = {}
            if part:
                _floating_images(package, part, images)
                _in_cell_images(package, part, wps_images, rich_images, images, rows)
            for refs in images.values():
                refs.sort(key=lambda ref: ref.col)
            sheets.append(Sheet(
                name=worksheet.title, rows=_trim(rows), images=images, truncated=truncated,
            ))
    finally:
        workbook.close()
    return Book(sheets=sheets, warnings=warnings, _zip=zf)


def _sheet_parts(package):
    """``{sheet name: part path}`` from the workbook relationships."""
    root = package.xml("xl/workbook.xml")
    if root is None:
        return {}
    rels = package.rels("xl/workbook.xml")
    result = {}
    for sheet in _descendants(root, "sheet"):
        rel = rels.get(_attr(sheet, "id"))
        if rel:
            result[sheet.get("name")] = rel[1]
    return result


def _xlsx_rows(worksheet):
    rows, truncated = [], False
    for row in worksheet.iter_rows(min_row=1, min_col=1, max_col=MAX_COLUMNS):
        if len(rows) >= MAX_ROWS:
            truncated = True
            break
        texts = []
        for cell in row:
            value = getattr(cell, "value", None)
            if isinstance(value, str) and value in ERROR_VALUES:
                # pictures in cells are read as errors by other programs
                value = None
            texts.append(format_value(value, getattr(cell, "number_format", None)))
        rows.append(texts)
    return rows, truncated


def _place(cell_from, cell_to):
    """Row and column of a picture: the cell that holds most of it."""
    def coord(node, name):
        child = _child(node, name)
        try:
            return int(child.text) if child is not None else 0
        except (TypeError, ValueError):
            return 0

    row, col = coord(cell_from, "row"), coord(cell_from, "col")
    if cell_to is None:
        return row, col
    to_row = coord(cell_to, "row")
    if to_row <= row:
        return row, col
    first = max(DEFAULT_ROW_EMU - coord(cell_from, "rowOff"), 0)
    last = min(coord(cell_to, "rowOff"), DEFAULT_ROW_EMU)
    if to_row - row >= 2:
        # a full row in the middle holds more than the partial ends
        return row + (to_row - row) // 2, col
    return (row, col) if first >= last else (to_row, col)


def _floating_images(package, sheet_part, images):
    for rel_type, drawing_part in package.rels(sheet_part).values():
        if not rel_type.endswith("/drawing"):
            continue
        root = package.xml(drawing_part)
        if root is None:
            continue
        drawing_rels = package.rels(drawing_part)
        for anchor in root:
            if _local(anchor.tag) not in ("twoCellAnchor", "oneCellAnchor"):
                continue
            cell_from = _child(anchor, "from")
            if cell_from is None:
                continue
            row, col = _place(cell_from, _child(anchor, "to"))
            for pic in _descendants(anchor, "pic"):
                blip = next(iter(_descendants(pic, "blip")), None)
                rel = drawing_rels.get(_attr(blip, "embed")) if blip is not None else None
                if rel:
                    images.setdefault(row, []).append(ImageRef(col=col, path=rel[1], kind="floating"))


def _wps_cell_images(package):
    """``{picture name: media path}`` of the WPS ``cellimages.xml`` part."""
    part = "xl/cellimages.xml"
    root = package.xml(part)
    if root is None:
        return {}
    rels = package.rels(part)
    result = {}
    for pic in _descendants(root, "pic"):
        props = next(iter(_descendants(pic, "cNvPr")), None)
        blip = next(iter(_descendants(pic, "blip")), None)
        if props is None or blip is None:
            continue
        rel = rels.get(_attr(blip, "embed"))
        if rel and props.get("name"):
            result[props.get("name")] = rel[1]
    return result


def _rich_value_images(package):
    """``{vm index (1-based): media path}`` of Excel 365 pictures in cells."""
    metadata = package.xml("xl/metadata.xml")
    values = package.xml("xl/richData/rdrichvalue.xml")
    if metadata is None or values is None:
        return {}
    # rich value structures: position of the picture key in each structure
    structures = []
    root = package.xml("xl/richData/rdrichvaluestructure.xml")
    for structure in _children(root, "s") if root is not None else []:
        keys = [key.get("n") for key in _children(structure, "k")]
        structures.append(keys.index("_rvRel:LocalImageIdentifier")
                          if "_rvRel:LocalImageIdentifier" in keys else None)
    # rich value -> relationship index
    rich_rel = {}
    for index, value in enumerate(_children(values, "rv")):
        try:
            position = structures[int(value.get("s") or 0)]
            items = _children(value, "v")
            if position is not None and position < len(items):
                rich_rel[index] = int(items[position].text)
        except (IndexError, TypeError, ValueError):
            continue
    # relationship index -> media path
    rel_part = "xl/richData/richValueRel.xml"
    rel_root = package.xml(rel_part)
    rels = package.rels(rel_part)
    media = []
    for rel in _children(rel_root, "rel") if rel_root is not None else []:
        target = rels.get(_attr(rel, "id"))
        media.append(target[1] if target else None)
    # value metadata (vm, 1-based) -> rich value index
    types = [t.get("name") for t in _descendants(metadata, "metadataType")]
    future = {}
    for block in _children(metadata, "futureMetadata"):
        future[block.get("name")] = [
            next((int(rvb.get("i")) for rvb in _descendants(bk, "rvb") if rvb.get("i")), None)
            for bk in _children(block, "bk")
        ]
    result = {}
    for vm_block in _children(metadata, "valueMetadata"):
        for vm, bk in enumerate(_children(vm_block, "bk"), start=1):
            rc = _child(bk, "rc")
            if rc is None:
                continue
            try:
                type_name = types[int(rc.get("t")) - 1]
                rich_index = future.get(type_name, [])[int(rc.get("v"))]
                path = media[rich_rel[rich_index]]
            except (IndexError, KeyError, TypeError, ValueError):
                continue
            if path:
                result[vm] = path
    return result


def _in_cell_images(package, sheet_part, wps_images, rich_images, images, rows):
    """Pictures held by the cells themselves (WPS DISPIMG, Excel 365)."""
    if not wps_images and not rich_images:
        return
    if sheet_part not in package.names:
        return
    with package.zf.open(sheet_part) as stream:
        for _event, cell in etree.iterparse(stream, events=("end",), tag="{*}c",
                                            resolve_entities=False, no_network=True):
            index = _cell_index(cell.get("r"))
            path, kind = None, None
            if index and rich_images and cell.get("vm"):
                try:
                    path, kind = rich_images.get(int(cell.get("vm"))), "excel"
                except ValueError:
                    path = None
            if index and not path and wps_images:
                formula = _child(cell, "f")
                value = _child(cell, "v")
                text = " ".join(
                    node.text for node in (formula, value) if node is not None and node.text
                )
                match = _DISPIMG_RE.search(text)
                if match:
                    path, kind = wps_images.get(match.group(1)), "wps"
            if path and index:
                row, col = index
                if col < MAX_COLUMNS:
                    images.setdefault(row, []).append(ImageRef(col=col, path=path, kind=kind))
                    if row < len(rows) and col < len(rows[row]):
                        rows[row][col] = ""
            cell.clear(keep_tail=True)


# ----------------------------------------------------------------------
# Header row
# ----------------------------------------------------------------------

def looks_like_number(text):
    return bool(_NUMBER_TEXT_RE.match(text or ""))


def guess_header_row(rows, scan=15):
    """Index of the row that most likely holds the column titles.

    Title rows ("Quotation", the customer name...) above the table have one or
    two filled cells: the header is the first row filled almost as much as the
    widest rows of the table, mostly with text, followed by a non-empty row.
    ``None`` when no row looks like titles: the file has no header row.
    """
    filled = [sum(1 for cell in row if cell.strip()) for row in rows[:200]]
    if not filled:
        return None
    widest = max(filled)
    for index in range(min(scan, len(rows))):
        count = filled[index]
        if count < 2 or count < widest * 0.5:
            continue
        texts = sum(1 for cell in rows[index] if cell.strip() and not looks_like_number(cell))
        if texts < count * 0.7:
            continue
        if index + 1 < len(rows) and filled[index + 1]:
            return index
    return None
