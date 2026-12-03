"""Prepare xlsx files for o-spreadsheet, and fix what it exports.

o-spreadsheet (the engine of the community ``spreadsheet`` module) converts an
xlsx file given as ``{part path: xml text}``. Its reader has gaps that change
the data of usual files, so the parts are corrected before they reach it:

* relationship targets written as absolute paths ("/xl/worksheets/sheet1.xml",
  openpyxl does that) are not found: the import crashes;
* drawings and charts written with a default namespace instead of the usual
  ``xdr:``/``c:`` prefixes are skipped: pictures and charts are lost;
* inline strings (``<is><t>``) are not read: the text of the cell is lost;
* text that looks like a number, a boolean or a formula ("001", "5%", "TRUE",
  "=A1") is re-parsed like typed input: "0012" becomes 12, an 18-digit ID loses
  its last digits. A leading apostrophe keeps it as text in o-spreadsheet,
  except in the cells with the text format ("@"): o-spreadsheet keeps their
  content as it is (and would show the apostrophe), they get the text itself;
* the alpha byte of ARGB colors, which Excel ignores, is applied: the colors
  openpyxl writes ("001F4E79" for ``Font(color="1F4E79")``) are transparent, a
  header in white on a colored fill disappears. Colors are made opaque;
* shared formulas (what a fill-down saves) are expanded with a regex that also
  shifts references found inside string literals: ``IF(A2="A01", ...)`` filled
  down becomes ``IF(A3="A2", ...)``. They are expanded here with openpyxl's
  formula translator instead;
* the default cell style (index 0) is ignored: WPS files (SimSun 11pt,
  vertically centered) turn into 10pt, bottom-aligned cells.

On export, the empty ``errorStyle`` written on data validations (invalid per
the schema) and the apostrophes added above are removed.
"""

import html
import io
import posixpath
import re
import zipfile
from collections import defaultdict
from xml.sax.saxutils import escape

from lxml import etree

try:
    from openpyxl.formula.translate import Translator
except ImportError:  # pragma: no cover - openpyxl is an Odoo requirement
    Translator = None

XLSX_MIMETYPES = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/wps-office.xlsx",
)

MAX_PARTS = 1000
MAX_UNZIPPED_SIZE = 50 * 1000 * 1000


class XlsxFileError(Exception):
    """The file can't be opened. ``reason`` is one of: not_zip, too_many_parts,
    too_big, corrupted."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def is_xlsx(mimetype, name):
    return mimetype in XLSX_MIMETYPES or (name or "").lower().endswith(".xlsx")


# ---------------------------------------------------------------------------
# Reading the package
# ---------------------------------------------------------------------------

def unzip_xlsx(raw):
    """Return ``(parts, images)``: the xml/rels parts as text, and the images
    of ``xl/media`` as bytes, both keyed by their path in the package."""
    stream = io.BytesIO(raw)
    if not zipfile.is_zipfile(stream):
        raise XlsxFileError("not_zip")
    parts, images = {}, {}
    total = 0
    with zipfile.ZipFile(stream) as package:
        infos = package.infolist()
        if len(infos) > MAX_PARTS:
            raise XlsxFileError("too_many_parts")
        names = {info.filename for info in infos}
        if "[Content_Types].xml" not in names or not any(n.startswith("xl/") for n in names):
            raise XlsxFileError("corrupted")
        for info in infos:
            name = info.filename
            is_xml = name.endswith((".xml", ".rels"))
            is_image = "/media/" in name and not name.endswith("/")
            if not (is_xml or is_image):
                continue
            total += info.file_size
            if total > MAX_UNZIPPED_SIZE:
                raise XlsxFileError("too_big")
            content = package.read(name)
            if is_xml:
                try:
                    parts[name] = content.decode("utf-8-sig")
                except UnicodeDecodeError as e:
                    raise XlsxFileError("corrupted") from e
            else:
                images[name] = content
    return parts, images


# ---------------------------------------------------------------------------
# Corrections before the import
# ---------------------------------------------------------------------------

_TARGET_RE = re.compile(r'(<Relationship\b[^>]*?\bTarget=")(/[^"]*)(")')


def fix_absolute_targets(path, text):
    """Rewrite absolute internal relationship targets relative to the part the
    ``.rels`` file describes (``xl/_rels/workbook.xml.rels`` -> ``xl/``)."""
    source_dir = posixpath.dirname(posixpath.dirname(path))

    def relative(match):
        if 'TargetMode="External"' in match.group(0):
            return match.group(0)
        target = posixpath.relpath(match.group(2).lstrip("/"), source_dir or ".")
        return match.group(1) + target + match.group(3)

    return _TARGET_RE.subn(relative, text)


_NS_PREFIXES = {
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}


def fix_drawing_prefixes(text):
    """Re-serialize a drawing or chart part with Excel's usual prefixes when it
    was written with a default namespace. Return ``(text, changed)``."""
    try:
        root = etree.fromstring(text.encode("utf-8"))
    except etree.XMLSyntaxError:
        return text, False
    if root.prefix or not any(el.prefix is None and isinstance(el.tag, str) and el.tag.startswith("{")
                              for el in root.iter()):
        return text, False

    def copy(element, parent=None):
        if parent is None:
            new = etree.Element(element.tag, nsmap=_NS_PREFIXES)
        else:
            new = etree.SubElement(parent, element.tag)
        for key, value in element.attrib.items():
            new.set(key, value)
        new.text, new.tail = element.text, element.tail
        for child in element:
            if isinstance(child.tag, str):
                copy(child, new)
        return new

    new_root = copy(root)
    return etree.tostring(new_root, xml_declaration=True, encoding="UTF-8", standalone=True).decode("utf-8"), True


# text re-parsed by o-spreadsheet: numbers (with separators, %, exponent), booleans, formulas
_PARSED_TEXT_RE = re.compile(
    r"^\s*(?:[+-]?(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s*%?|TRUE|FALSE|=.*)\s*$",
    re.IGNORECASE | re.DOTALL,
)


def protect_text(xml_text):
    """Prefix an apostrophe to (xml-escaped) cell text o-spreadsheet would
    re-parse into a number, a boolean or a formula."""
    if xml_text and not xml_text.startswith("'") and _PARSED_TEXT_RE.match(html.unescape(xml_text)):
        return "'" + xml_text, True
    return xml_text, False


_INLINE_RE = re.compile(r'<c\b([^>]*?)\st="inlineStr"([^>]*?)(?<!/)>\s*<is>(.*?)</is>', re.DOTALL)
_T_RE = re.compile(r"<t\b[^>]*>(.*?)</t>", re.DOTALL)
_PHONETIC_RE = re.compile(r"<rPh\b.*?</rPh>", re.DOTALL)
_STYLE_RE = re.compile(r'\ss="(\d+)"')


def _cell_style(attrs):
    style = _STYLE_RE.search(attrs)
    return style.group(1) if style else "0"


def fix_inline_strings(text, text_styles=frozenset()):
    """Turn inline-string cells into plain string cells read from ``<v>``
    (the rich runs of an inline string are flattened). The text is protected
    (:func:`protect_text`) unless the style of the cell, an index of
    ``text_styles``, has the text format. Return ``(text, count)``."""
    def plain(match):
        body = "".join(_T_RE.findall(_PHONETIC_RE.sub("", match.group(3))))
        if _cell_style(match.group(1) + match.group(2)) not in text_styles:
            body, _protected = protect_text(body)
        return f'<c{match.group(1)} t="str"{match.group(2)}><v>{body}</v>'

    return _INLINE_RE.subn(plain, text)


_SST_ITEM_RE = re.compile(r"(<si>\s*<t\b[^>]*>)(.*?)(</t>\s*</si>)", re.DOTALL)
_SI_RE = re.compile(r"<si\b[^>]*?(?:/>|>.*?</si>)", re.DOTALL)


def protected_shared_strings(text):
    """``{index: xml text}`` of the shared strings that
    :func:`protect_shared_strings` prefixes with an apostrophe, as they are
    before the prefix."""
    found = {}
    for index, item in enumerate(_SI_RE.findall(text)):
        simple = _SST_ITEM_RE.fullmatch(item)
        if simple and protect_text(simple.group(2))[1]:
            found[index] = simple.group(2)
    return found


_V_INDEX_RE = re.compile(r"<v>\s*(\d+)\s*</v>")
_SHARED_TYPE_RE = re.compile(r'\st="s"')


def unprotect_text_cells(sheet_text, text_styles, protected):
    """o-spreadsheet keeps the content of a cell with the text format as it is,
    an apostrophe added by :func:`protect_text` included: a shared-string cell
    of one of ``text_styles`` whose string is ``protected`` (see
    :func:`protected_shared_strings`) gets that string itself, as a string
    cell. Return ``(text, count)``."""
    if not text_styles or not protected:
        return sheet_text, 0
    count = 0

    def plain(match):
        nonlocal count
        attrs = match.group(1)
        if not _SHARED_TYPE_RE.search(attrs) or _cell_style(attrs) not in text_styles:
            return match.group(0)
        index = _V_INDEX_RE.search(match.group(2))
        if not index or int(index.group(1)) not in protected:
            return match.group(0)
        count += 1
        attrs = _SHARED_TYPE_RE.sub(' t="str"', attrs)
        return f"<c{attrs}><v>{protected[int(index.group(1))]}</v></c>"

    return _CELL_RE.sub(plain, sheet_text), count


def protect_shared_strings(text):
    count = 0

    def protect(match):
        nonlocal count
        value, protected = protect_text(match.group(2))
        count += protected
        return match.group(1) + value + match.group(3)

    return _SST_ITEM_RE.sub(protect, text), count


_CELL_RE = re.compile(r"<c\b([^>]*?)(?<!/)>(.*?)</c>", re.DOTALL)
_FORMULA_RE = re.compile(r"<f\b([^>]*?)(?:/>|>(.*?)</f>)", re.DOTALL)
_ATTR_RE = re.compile(r'([\w:]+)="([^"]*)"')
_REF_RE = re.compile(r'\br="([A-Z]+[0-9]+)"')


def _attrs(text):
    return dict(_ATTR_RE.findall(text))


def expand_shared_formulas(text):
    """Write every shared formula of a worksheet as a plain formula, translated
    with openpyxl (which leaves string literals alone). Return ``(text, count)``."""
    if Translator is None or 't="shared"' not in text:
        return text, 0
    masters = {}
    for cell in _CELL_RE.finditer(text):
        formula = _FORMULA_RE.search(cell.group(2))
        if not formula:
            continue
        attrs = _attrs(formula.group(1))
        ref = _REF_RE.search(cell.group(1))
        if attrs.get("t") == "shared" and formula.group(2) and ref:
            masters[attrs.get("si")] = (ref.group(1), html.unescape(formula.group(2)))
    if not masters:
        return text, 0
    count = 0

    def rewrite(cell):
        nonlocal count
        formula = _FORMULA_RE.search(cell.group(2))
        if not formula:
            return cell.group(0)
        attrs = _attrs(formula.group(1))
        ref = _REF_RE.search(cell.group(1))
        master = masters.get(attrs.get("si"))
        if attrs.get("t") != "shared" or not master or not ref:
            return cell.group(0)
        origin, source = master
        if ref.group(1) == origin:
            expanded = source
        else:
            try:
                expanded = Translator("=" + source, origin=origin).translate_formula(ref.group(1))[1:]
            except Exception:  # noqa: BLE001 - keep the cell as it was rather than fail the import
                return cell.group(0)
        kept = "".join(f' {k}="{v}"' for k, v in attrs.items() if k not in ("t", "si", "ref"))
        body = cell.group(2)
        body = body[:formula.start()] + f"<f{kept}>{escape(expanded)}</f>" + body[formula.end():]
        count += 1
        return f"<c{cell.group(1)}>{body}</c>"

    return _CELL_RE.sub(rewrite, text), count


_CELL_XFS_RE = re.compile(r"(<cellXfs\b[^>]*>)(.*?)(</cellXfs>)", re.DOTALL)
_XF_RE = re.compile(r"<xf\b[^>]*?(?:/>|>.*?</xf>)", re.DOTALL)
_CELL_OPEN_RE = re.compile(r"<c\b([^>]*?)(/?)>")


def default_style_copy(styles_text):
    """o-spreadsheet ignores the default cell style (index 0). Append a copy of
    it to ``cellXfs`` and return ``(styles_text, new_index)``, or
    ``(styles_text, None)`` when the default style is plain (nothing to keep)."""
    block = _CELL_XFS_RE.search(styles_text)
    if not block:
        return styles_text, None
    xfs = _XF_RE.findall(block.group(2))
    if not xfs:
        return styles_text, None
    first = xfs[0]
    fonts = re.search(r"<fonts\b[^>]*>(.*?)</fonts>", styles_text, re.DOTALL)
    font_list = re.findall(r"<font\b.*?</font>|<font\b[^>]*/>", fonts.group(1), re.DOTALL) if fonts else []
    font_id = int(_attrs(first.split(">", 1)[0]).get("fontId", 0) or 0)
    font = font_list[font_id] if font_id < len(font_list) else ""
    font_size = re.search(r'<sz val="([\d.]+)"', font)
    plain = "<alignment" not in first and (not font_size or float(font_size.group(1)) == 10)
    if plain:
        return styles_text, None
    new_index = len(xfs)
    opening = re.sub(r'\bcount="\d+"', f'count="{new_index + 1}"', block.group(1))
    new_block = opening + block.group(2) + first + block.group(3)
    return styles_text[:block.start()] + new_block + styles_text[block.end():], new_index


_NUMFMT_TAG_RE = re.compile(r"<numFmt\b[^>]*>")
TEXT_NUMFMT_ID = "49"  # built-in "@"


def text_styles(styles_text):
    """Indexes (as strings) of the cell styles (``cellXfs``) whose number
    format is the text format "@"."""
    text_ids = {TEXT_NUMFMT_ID}
    for tag in _NUMFMT_TAG_RE.findall(styles_text):
        attrs = _attrs(tag)
        if html.unescape(attrs.get("formatCode", "")).strip() == "@":
            text_ids.add(attrs.get("numFmtId"))
    block = _CELL_XFS_RE.search(styles_text)
    if not block:
        return set()
    return {
        str(index) for index, xf in enumerate(_XF_RE.findall(block.group(2)))
        if _attrs(xf.split(">", 1)[0]).get("numFmtId", "0") in text_ids
    }


_ARGB_RE = re.compile(r'(\brgb=")([0-9A-Fa-f]{2})([0-9A-Fa-f]{6}")')


def opaque_colors(text):
    """Make the ARGB colors (``rgb="AARRGGBB"``) of styles and worksheets
    opaque: Excel ignores their alpha byte, o-spreadsheet applies it.
    Return ``(text, count)``."""
    count = 0

    def opaque(match):
        nonlocal count
        if match.group(2).upper() == "FF":
            return match.group(0)
        count += 1
        return match.group(1) + "FF" + match.group(3)

    return _ARGB_RE.sub(opaque, text), count


def apply_default_style(sheet_text, style_index):
    """Point the cells of a worksheet that use the default style at its copy."""
    count = 0

    def restyle(match):
        nonlocal count
        attrs = match.group(1)
        style = re.search(r'\bs="(\d+)"', attrs)
        if style and style.group(1) != "0":
            return match.group(0)
        count += 1
        if style:
            attrs = attrs[:style.start()] + f's="{style_index}"' + attrs[style.end():]
        else:
            attrs += f' s="{style_index}"'
        return f"<c{attrs}{match.group(2)}>"

    data = re.search(r"<sheetData\b.*?</sheetData>", sheet_text, re.DOTALL)
    if not data:
        return sheet_text, 0
    new_data = _CELL_OPEN_RE.sub(restyle, data.group(0))
    return sheet_text[:data.start()] + new_data + sheet_text[data.end():], count


def is_worksheet(path):
    return path.startswith("xl/worksheets/") and path.endswith(".xml") and "/_rels/" not in path


# ---------------------------------------------------------------------------
# Chinese (non-ASCII) text in number formats
# ---------------------------------------------------------------------------
#
# Excel and WPS take literal characters such as 年, 元 or ¥ in a format without
# quotes (yyyy年m月d日, ¥#,##0.00). o-spreadsheet rejects them: the cells
# lose their format and TEXT(date, "yyyy年m月d日") gives #ERROR. They are quoted.

def quote_format_text(fmt):
    """Wrap the unquoted non-ASCII characters of a number format in quotes."""
    out, i, n = [], 0, len(fmt)
    while i < n:
        char = fmt[i]
        if char == '"':
            end = fmt.find('"', i + 1)
            end = n - 1 if end < 0 else end
            out.append(fmt[i:end + 1])
            i = end + 1
        elif char == "\\" and i + 1 < n:
            out.append(fmt[i:i + 2])
            i += 2
        elif char == "[":
            end = fmt.find("]", i + 1)
            end = n - 1 if end < 0 else end
            out.append(fmt[i:end + 1])
            i = end + 1
        elif ord(char) > 127:
            start = i
            while i < n and ord(fmt[i]) > 127:
                i += 1
            out.append('"' + fmt[start:i] + '"')
        else:
            out.append(char)
            i += 1
    return "".join(out)


def escape_format_text(fmt):
    """Write the literal text of a format with backslashes: the quoted text
    and the unquoted non-ASCII characters (yyyy"年"m月 -> yyyy\\年m\\月).
    The format given to TEXT() needs this form in o-spreadsheet, quotes
    inside a formula string are not understood there; Excel reads it too."""
    out, i, n = [], 0, len(fmt)
    while i < n:
        char = fmt[i]
        if char == '"':
            end = fmt.find('"', i + 1)
            end = n if end < 0 else end
            out.extend("\\" + c for c in fmt[i + 1:end])
            i = end + 1
        elif char == "\\" and i + 1 < n:
            out.append(fmt[i:i + 2])
            i += 2
        elif char == "[":
            end = fmt.find("]", i + 1)
            end = n - 1 if end < 0 else end
            out.append(fmt[i:end + 1])
            i = end + 1
        elif ord(char) > 127:
            out.append("\\" + char)
            i += 1
        else:
            out.append(char)
            i += 1
    return "".join(out)


_NUMFMT_RE = re.compile(r'(<numFmt\b[^>]*\bformatCode=")([^"]*)(")')


def quote_numfmts(styles_text):
    """Quote the non-ASCII text of the custom number formats. Return ``(text, count)``."""
    count = 0

    def fix(match):
        nonlocal count
        code = html.unescape(match.group(2))
        new = quote_format_text(code)
        if new == code:
            return match.group(0)
        count += 1
        return match.group(1) + escape(new, {'"': "&quot;"}) + match.group(3)

    return _NUMFMT_RE.sub(fix, styles_text), count


def _skip_string(text, i):
    """Index after the formula string literal starting at ``i`` ("" is a quote)."""
    j = i + 1
    while j < len(text):
        if text[j] == '"':
            if j + 1 < len(text) and text[j + 1] == '"':
                j += 2
                continue
            return j + 1
        j += 1
    return j


def _text_format_spans(formula):
    """Spans of the second argument of every TEXT( call of a formula."""
    spans, i, n = [], 0, len(formula)
    while i < n:
        if formula[i] == '"':
            i = _skip_string(formula, i)
            continue
        if formula[i:i + 5].upper() == "TEXT(" and (i == 0 or not (formula[i - 1].isalnum() or formula[i - 1] in "._")):
            j, depth, second = i + 5, 0, None
            while j < n:
                char = formula[j]
                if char == '"':
                    j = _skip_string(formula, j)
                    continue
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        if second is not None:
                            spans.append((second, j))
                        break
                    depth -= 1
                elif char == "," and depth == 0:
                    if second is None:
                        second = j + 1
                    else:
                        spans.append((second, j))
                        break
                j += 1
            i += 5
            continue
        i += 1
    return spans


def quote_text_function_formats(formula):
    """Escape the literal text of the formats given to TEXT() (see
    ``escape_format_text``), when they hold non-ASCII text or quotes."""
    for start, end in reversed(_text_format_spans(formula)):
        argument = formula[start:end]
        literal = argument.strip()
        if len(literal) < 2 or literal[0] != '"' or _skip_string(literal, 0) != len(literal):
            continue  # not a plain string literal
        fmt = literal[1:-1].replace('""', '"')
        if fmt.isascii() and '"' not in fmt:
            continue
        new = escape_format_text(fmt)
        if new != fmt:
            formula = formula[:start] + argument.replace(literal, '"' + new + '"') + formula[end:]
    return formula


def excel_string_escapes(formula):
    """A quote inside a formula string is written "" in Excel and \\" in
    o-spreadsheet (which writes "" again on export, but does not read it)."""
    out, i, n = [], 0, len(formula)
    while i < n:
        if formula[i] != '"':
            out.append(formula[i])
            i += 1
            continue
        end = _skip_string(formula, i)
        literal = formula[i:end]
        if len(literal) >= 2 and literal.endswith('"'):
            literal = '"' + literal[1:-1].replace('""', '\\"') + '"'
        out.append(literal)
        i = end
    return "".join(out)


_FORMULA_ELEMENT_RE = re.compile(r"(<f\b[^>]*>)(.*?)(</f>)", re.DOTALL)


def fix_formula_strings(sheet_text):
    """Quote the non-ASCII text of the TEXT() formats, and write the quotes
    inside the strings of the formulas the o-spreadsheet way."""
    count = 0

    def fix(match):
        nonlocal count
        formula = html.unescape(match.group(2))
        if '"' not in formula:
            return match.group(0)
        new = formula
        if "TEXT(" in new.upper():
            new = quote_text_function_formats(new)
        new = excel_string_escapes(new)
        if new == formula:
            return match.group(0)
        count += 1
        return match.group(1) + escape(new) + match.group(3)

    return _FORMULA_ELEMENT_RE.sub(fix, sheet_text), count


# ---------------------------------------------------------------------------
# WPS pictures embedded in cells
# ---------------------------------------------------------------------------
#
# WPS stores the pictures "embedded in a cell" in xl/cellimages.xml (a WPS-only
# part) and shows them with a =DISPIMG("ID_...", 1) formula in the cell.
# o-spreadsheet knows neither: the cell shows #NAME? and the picture is lost.
# They are turned into regular pictures of the sheet drawing, anchored on
# their cell, scaled to fit it and centered, and the formula is removed.

EMU_PER_PIXEL = 9525
DRAWING_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.drawing+xml"
REL_DRAWING = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
REL_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
_DISPIMG_RE = re.compile(r'^\s*(?:_xlfn\.)?DISPIMG\(\s*"([^"]+)"\s*(?:,\s*\d+\s*)?\)\s*$', re.IGNORECASE)
_SHEET_TAIL_ELEMENTS = ("<legacyDrawing", "<legacyDrawingHF", "<drawingHF", "<picture", "<oleObjects",
                        "<controls", "<webPublishItems", "<tableParts", "<extLst", "</worksheet>")


def _rels_path(part):
    directory, name = posixpath.split(part)
    return posixpath.join(directory, "_rels", name + ".rels")


def _relationships(text):
    """``{id: (type, target)}`` of a ``.rels`` part."""
    rels = {}
    for match in re.finditer(r"<Relationship\b[^>]*>", text or ""):
        attrs = _attrs(match.group(0))
        rels[attrs.get("Id")] = (attrs.get("Type", ""), attrs.get("Target", ""), attrs.get("TargetMode"))
    return rels


def _resolve(part, target):
    """Absolute package path of a relationship target of ``part``."""
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), target))


def _wps_cell_images(parts):
    """``{image id: (media path, cx, cy)}`` from xl/cellimages.xml."""
    text = parts.get("xl/cellimages.xml")
    if not text:
        return {}
    rels = _relationships(parts.get("xl/_rels/cellimages.xml.rels"))
    images = {}
    for block in re.findall(r"<(?:\w+:)?cellImage\b.*?</(?:\w+:)?cellImage>", text, re.DOTALL):
        name = re.search(r'<(?:\w+:)?cNvPr\b[^>]*\bname="([^"]+)"', block)
        embed = re.search(r'<(?:\w+:)?blip\b[^>]*\br:embed="([^"]+)"', block)
        ext = re.search(r'<(?:\w+:)?ext\b[^>]*\bcx="(\d+)"[^>]*\bcy="(\d+)"', block)
        if not (name and embed and embed.group(1) in rels):
            continue
        _type, target, mode = rels[embed.group(1)]
        if mode == "External":
            continue
        path = _resolve("xl/cellimages.xml", target)
        size = (int(ext.group(1)), int(ext.group(2))) if ext else (952500, 952500)
        images[html.unescape(name.group(1))] = (path, *size)
    return images


def _column_index(letters):
    index = 0
    for char in letters:
        index = index * 26 + ord(char) - 64
    return index - 1


def _sheet_geometry(sheet_text):
    """Functions giving the width of a column and the height of a row in
    pixels, and the merged ranges of the sheet (by top-left cell)."""
    fmt = _attrs((re.search(r"<sheetFormatPr\b[^>]*>", sheet_text) or re.match("", "")).group(0))
    default_width = float(fmt.get("defaultColWidth") or (float(fmt.get("baseColWidth") or 8) + 0.71))
    default_height = float(fmt.get("defaultRowHeight") or 15)
    widths = {}
    for col in re.findall(r"<col\b[^>]*>", sheet_text):
        attrs = _attrs(col)
        if "width" in attrs:
            for index in range(int(attrs.get("min", 1)) - 1, int(attrs.get("max", 1))):
                widths[index] = float(attrs["width"]) if attrs.get("hidden") != "1" else 0
    heights = {}
    for row in re.findall(r"<row\b[^>]*>", sheet_text):
        attrs = _attrs(row)
        if "ht" in attrs and "r" in attrs:
            heights[int(attrs["r"]) - 1] = float(attrs["ht"]) if attrs.get("hidden") != "1" else 0
    merges = {}
    for ref in re.findall(r'<mergeCell\b[^>]*\bref="([A-Z]+)(\d+):([A-Z]+)(\d+)"', sheet_text):
        col1, row1, col2, row2 = _column_index(ref[0]), int(ref[1]) - 1, _column_index(ref[2]), int(ref[3]) - 1
        merges[(col1, row1)] = (col2, row2)

    def width(col):
        return round(widths.get(col, default_width) * 7 + 5)

    def height(row):
        return round(heights.get(row, default_height) * 96 / 72)

    return width, height, merges


def _picture_anchor(number, col, row, rel_id, name, cell_size, image_size):
    """A picture of the drawing, on its cell, scaled to fit and centered."""
    cell_w, cell_h = cell_size
    img_w, img_h = (max(1, image_size[0] / EMU_PER_PIXEL), max(1, image_size[1] / EMU_PER_PIXEL))
    padding = 2
    if cell_w > 2 * padding + 4 and cell_h > 2 * padding + 4:
        scale = min((cell_w - 2 * padding) / img_w, (cell_h - 2 * padding) / img_h)
    else:  # hidden or tiny cell: keep a visible size
        scale = min(1, 120 / max(img_w, img_h))
    width, height = max(1, round(img_w * scale)), max(1, round(img_h * scale))
    off_x, off_y = max(0, (cell_w - width) // 2), max(0, (cell_h - height) // 2)
    namespaces = " ".join(f'xmlns:{prefix}="{_NS_PREFIXES[prefix]}"' for prefix in ("xdr", "a", "r"))
    return (
        f"<xdr:oneCellAnchor {namespaces}>"
        f"<xdr:from><xdr:col>{col}</xdr:col><xdr:colOff>{off_x * EMU_PER_PIXEL}</xdr:colOff>"
        f"<xdr:row>{row}</xdr:row><xdr:rowOff>{off_y * EMU_PER_PIXEL}</xdr:rowOff></xdr:from>"
        f'<xdr:ext cx="{width * EMU_PER_PIXEL}" cy="{height * EMU_PER_PIXEL}"/>'
        f'<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{number}" name="{escape(name, {chr(34): "&quot;"})}"/>'
        f'<xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>'
        f'<xdr:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
        f'<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width * EMU_PER_PIXEL}" cy="{height * EMU_PER_PIXEL}"/>'
        f'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic>'
        f"<xdr:clientData/></xdr:oneCellAnchor>"
    )


def _sheet_drawing(parts, sheet_path):
    """Path of the drawing of a sheet, created (with its relationship, content
    type and ``<drawing>`` element) when the sheet has none."""
    rels_path = _rels_path(sheet_path)
    rels_text = parts.get(rels_path)
    for _rel_id, (rel_type, target, _mode) in _relationships(rels_text).items():
        if rel_type == REL_DRAWING:
            path = _resolve(sheet_path, target)
            if path in parts:
                return path
    number = 1
    while f"xl/drawings/drawing{number}.xml" in parts:
        number += 1
    path = f"xl/drawings/drawing{number}.xml"
    parts[path] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<xdr:wsDr xmlns:xdr="{_NS_PREFIXES["xdr"]}" xmlns:a="{_NS_PREFIXES["a"]}" xmlns:r="{_NS_PREFIXES["r"]}">'
        "</xdr:wsDr>"
    )
    rel_id = "rIdCuxDrawing1"
    relationship = f'<Relationship Id="{rel_id}" Type="{REL_DRAWING}" Target="../drawings/drawing{number}.xml"/>'
    if rels_text:
        parts[rels_path] = rels_text.replace("</Relationships>", relationship + "</Relationships>")
    else:
        parts[rels_path] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{relationship}</Relationships>"
        )
    sheet = parts[sheet_path]
    position = min((i for i in (sheet.find(tag) for tag in _SHEET_TAIL_ELEMENTS) if i >= 0), default=len(sheet))
    element = f'<drawing xmlns:r="{_NS_PREFIXES["r"]}" r:id="{rel_id}"/>'
    parts[sheet_path] = sheet[:position] + element + sheet[position:]
    types = parts.get("[Content_Types].xml", "")
    override = f'<Override PartName="/{path}" ContentType="{DRAWING_CONTENT_TYPE}"/>'
    parts["[Content_Types].xml"] = types.replace("</Types>", override + "</Types>")
    return path


def convert_wps_cell_images(parts):
    """Turn the WPS cell pictures into pictures of the sheet drawings.
    Return ``(converted, left)``: cells converted, DISPIMG cells left as they
    were (picture not found, or DISPIMG inside a bigger formula)."""
    images = _wps_cell_images(parts)
    converted = left = 0
    if not images:
        return converted, left
    for sheet_path in [p for p in parts if is_worksheet(p)]:
        sheet = parts[sheet_path]
        if "DISPIMG" not in sheet.upper():
            continue
        found = []

        def clear(cell):
            nonlocal left
            formula = _FORMULA_RE.search(cell.group(2))
            ref = re.search(r'\br="([A-Z]+)(\d+)"', cell.group(1))
            if not formula or not ref or "DISPIMG" not in (formula.group(2) or "").upper():
                return cell.group(0)
            match = _DISPIMG_RE.match(html.unescape(formula.group(2) or ""))
            if not match or match.group(1) not in images:
                left += 1
                return cell.group(0)
            found.append((_column_index(ref.group(1)), int(ref.group(2)) - 1, match.group(1)))
            attrs = re.sub(r'\st="[^"]*"', "", cell.group(1))
            return f"<c{attrs}/>"

        sheet = _CELL_RE.sub(clear, sheet)
        if not found:
            continue
        parts[sheet_path] = sheet
        width, height, merges = _sheet_geometry(sheet)
        drawing_path = _sheet_drawing(parts, sheet_path)
        drawing_rels_path = _rels_path(drawing_path)
        drawing_rels = parts.get(drawing_rels_path) or (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')
        image_rels = {}
        anchors = []
        for number, (col, row, image_id) in enumerate(found, start=1):
            media, cx, cy = images[image_id]
            if media not in image_rels:
                rel_id = f"rIdCuxImage{len(image_rels) + 1}"
                image_rels[media] = rel_id
                target = posixpath.relpath(media, posixpath.dirname(drawing_path))
                drawing_rels = drawing_rels.replace(
                    "</Relationships>", f'<Relationship Id="{rel_id}" Type="{REL_IMAGE}" Target="{target}"/></Relationships>')
            last_col, last_row = merges.get((col, row), (col, row))
            cell_size = (sum(width(c) for c in range(col, last_col + 1)),
                         sum(height(r) for r in range(row, last_row + 1)))
            anchors.append(_picture_anchor(5000 + number, col, row, image_rels[media], image_id, cell_size, (cx, cy)))
        parts[drawing_rels_path] = drawing_rels
        drawing = parts[drawing_path]
        closing = re.search(r"</(\w+:)?wsDr>\s*$", drawing)
        parts[drawing_path] = drawing[:closing.start()] + "".join(anchors) + drawing[closing.start():]
        converted += len(found)
    return converted, left


def _rels_source(rels_path):
    """The part a ``.rels`` file describes (``xl/_rels/workbook.xml.rels`` ->
    ``xl/workbook.xml``, ``_rels/.rels`` -> the package root)."""
    directory, name = posixpath.split(rels_path)
    return posixpath.join(posixpath.dirname(directory), name[:-len(".rels")])


def normalize_media_names(parts, images):
    """o-spreadsheet only takes ``.../media/image*`` files as pictures: give
    the other pictures such a name, in ``images`` and in the relationships
    pointing at them. Return the number of renamed pictures."""
    renames = {}
    for path in sorted(images):
        if "media/image" not in path:
            directory, name = posixpath.split(path)
            extension = posixpath.splitext(name)[1]
            number = 1
            while f"{directory}/image_cux{number}{extension}" in images or \
                    f"{directory}/image_cux{number}{extension}" in renames.values():
                number += 1
            renames[path] = f"{directory}/image_cux{number}{extension}"
    if not renames:
        return 0
    for old, new in renames.items():
        images[new] = images.pop(old)
    for rels_path in [p for p in parts if p.endswith(".rels")]:
        source = _rels_source(rels_path)

        def retarget(match):
            attrs = _attrs(match.group(0))
            target = attrs.get("Target", "")
            if attrs.get("TargetMode") == "External" or _resolve(source, target) not in renames:
                return match.group(0)
            new = posixpath.relpath(renames[_resolve(source, target)], posixpath.dirname(source) or ".")
            return match.group(0).replace(f'Target="{target}"', f'Target="{new}"')

        parts[rels_path] = re.sub(r"<Relationship\b[^>]*>", retarget, parts[rels_path])
    return len(renames)


def normalize_parts(parts, images=None):
    """Apply every correction to the parts (in place), and to the names of the
    ``images`` when given. Return the counts of what was changed, for logs and
    tests."""
    stats = defaultdict(int)
    if images:
        stats["renamed_images"] = normalize_media_names(parts, images)
    for path in list(parts):
        if path.endswith(".rels"):
            parts[path], n = fix_absolute_targets(path, parts[path])
            stats["absolute_targets"] += n
        elif re.match(r"xl/(drawings|charts)/[^/]+\.xml$", path):
            parts[path], changed = fix_drawing_prefixes(parts[path])
            stats["drawing_prefixes"] += changed
    protected = {}
    if "xl/sharedStrings.xml" in parts:
        protected = protected_shared_strings(parts["xl/sharedStrings.xml"])
        parts["xl/sharedStrings.xml"], n = protect_shared_strings(parts["xl/sharedStrings.xml"])
        stats["protected_texts"] += n
    style_index = None
    text_style_ids = set()
    if "xl/styles.xml" in parts:
        parts["xl/styles.xml"], stats["quoted_number_formats"] = quote_numfmts(parts["xl/styles.xml"])
        parts["xl/styles.xml"], style_index = default_style_copy(parts["xl/styles.xml"])
        parts["xl/styles.xml"], n = opaque_colors(parts["xl/styles.xml"])
        stats["opaque_colors"] += n
        text_style_ids = text_styles(parts["xl/styles.xml"])
    for path in [p for p in parts if is_worksheet(p)]:
        text = parts[path]
        text, n = opaque_colors(text)
        stats["opaque_colors"] += n
        text, n = fix_inline_strings(text, text_style_ids)
        stats["inline_strings"] += n
        text, n = unprotect_text_cells(text, text_style_ids, protected)
        stats["text_format_cells"] += n
        text, n = expand_shared_formulas(text)
        stats["shared_formulas"] += n
        text, n = fix_formula_strings(text)
        stats["formula_strings"] += n
        if style_index is not None:
            text, n = apply_default_style(text, style_index)
            stats["default_style_cells"] += n
        parts[path] = text
    # after the shared formulas are expanded: every DISPIMG cell has its formula
    stats["wps_cell_images"], stats["wps_cell_images_left"] = convert_wps_cell_images(parts)
    return dict(stats)


# ---------------------------------------------------------------------------
# What o-spreadsheet does not keep (besides the styles it reports itself)
# ---------------------------------------------------------------------------

def scan_unsupported(parts):
    """Return the codes of the features of the file that are lost in an
    o-spreadsheet. Styles and number formats are reported by o-spreadsheet
    itself in the browser, these are the parts of the file it ignores."""
    found = []
    names = set(parts)
    sheets = [parts[p] for p in parts if is_worksheet(p)]
    if any(re.match(r"xl/(?:comments\d*\.xml$|comments/|threadedComments/)", p) for p in names):
        found.append("comments")
    if "xl/cellimages.xml" in names:
        found.append("wps_cell_images")
    workbook = parts.get("xl/workbook.xml", "")
    if any(re.search(r'<pageSetup\b[^>]*(?:orientation="landscape"|fitTo(?:Width|Height)=)', s)
           or "<oddHeader>" in s or "<oddFooter>" in s for s in sheets) \
            or "_xlnm.Print_Area" in workbook or "_xlnm.Print_Titles" in workbook:
        found.append("print_settings")
    if any("<autoFilter" in s for s in sheets):
        found.append("auto_filter")
    sst = parts.get("xl/sharedStrings.xml", "")
    if re.search(r"<si>\s*<r>", sst) or any("<is><r>" in s for s in sheets):
        found.append("rich_text")
    if any("xdr:sp>" in parts[p] or "<sp>" in parts[p] for p in names if p.startswith("xl/drawings/") and p.endswith(".xml")):
        found.append("shapes")
    if any("sparklineGroup" in s for s in sheets):
        found.append("sparklines")
    if any(p.startswith("xl/externalLinks/") for p in names):
        found.append("external_links")
    if any(re.search(r"\bNUMBERSTRING\(", s) for s in sheets):
        found.append("wps_functions")
    if any("<sheetProtection" in s for s in sheets):
        found.append("sheet_protection")
    return found


# ---------------------------------------------------------------------------
# Corrections after the export
# ---------------------------------------------------------------------------

_APOSTROPHE_T_RE = re.compile(r"(<t\b[^>]*>)'")


def fix_exported_files(files):
    """Fix the ``{path, content}`` list returned by ``model.exportXLSX()``."""
    for file in files:
        content = file.get("content")
        if not isinstance(content, str):
            continue
        if 'errorStyle=""' in content:
            content = content.replace(' errorStyle=""', "")
        if file.get("path") == "xl/sharedStrings.xml":
            content = _APOSTROPHE_T_RE.sub(r"\1", content)
        file["content"] = content
    return files
