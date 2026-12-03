"""Read a Word document (.docx) into rows of cells.

Paragraphs become one-cell rows (a line break starts a new row), tables
become rows of cells: merged cells are repeated as empty cells so that the
columns stay aligned. Pictures inside table cells are kept with their row and
column, as for a spreadsheet. The page header of the document (where the
letterhead usually is) comes first.
"""

import posixpath

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _rels(zf, part):
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", name + ".rels")
    result = {}
    if path not in zf.namelist():
        return result
    root = etree.fromstring(zf.read(path), parser=_PARSER)
    for rel in root:
        target = rel.get("Target") or ""
        if rel.get("TargetMode") == "External":
            continue
        full = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
        result[rel.get("Id")] = (rel.get("Type") or "", full)
    return result


def _paragraph_lines(paragraph):
    """Text lines of a paragraph: runs, tabs as wide gaps, breaks as new lines."""
    lines, current = [], []
    for node in paragraph.iter():
        tag = _local(node.tag)
        if tag == "t" and node.text:
            current.append(node.text)
        elif tag == "tab" and _local(node.getparent().tag) == "r":
            current.append("　　")
        elif tag in ("br", "cr"):
            lines.append("".join(current))
            current = []
    lines.append("".join(current))
    return [line.strip() for line in lines]


def _cell_text(cell):
    lines = []
    for paragraph in cell.iter(f"{W}p"):
        lines += [line for line in _paragraph_lines(paragraph) if line]
    return " ".join(lines)


def _cell_images(cell, rels):
    paths = []
    for blip in cell.iter():
        if _local(blip.tag) == "blip" and blip.get(R_EMBED) in rels:
            paths.append(rels[blip.get(R_EMBED)][1])
    return paths


def _span(cell):
    props = cell.find(f"{W}tcPr")
    if props is None:
        return 1, False
    span = props.find(f"{W}gridSpan")
    vmerge = props.find(f"{W}vMerge")
    continued = vmerge is not None and vmerge.get(f"{W}val") != "restart"
    try:
        return max(int(span.get(f"{W}val")), 1) if span is not None else 1, continued
    except (TypeError, ValueError):
        return 1, continued


def _walk(container, rels, rows, images):
    for child in container:
        tag = _local(child.tag)
        if tag == "p":
            rows += [[line] for line in _paragraph_lines(child) if line]
        elif tag == "tbl":
            for tr in child.iter(f"{W}tr"):
                if tr.getparent() is not child:
                    continue  # nested tables are read as the text of their cell
                row, col = [], 0
                for cell in tr.findall(f"{W}tc"):
                    span, continued = _span(cell)
                    paths = [] if continued else _cell_images(cell, rels)
                    if paths:
                        images[(len(rows), col)] = paths
                    row.append("" if continued else _cell_text(cell))
                    row += [""] * (span - 1)
                    col += span
                rows.append(row)
            rows.append([])
        elif tag in ("sdt", "sdtContent", "customXml", "smartTag"):
            _walk(child, rels, rows, images)


def read_docx(zf, max_rows, max_columns):
    """``(rows, images)`` where images maps ``(row, col)`` to zip paths."""
    part = "word/document.xml"
    root = etree.fromstring(zf.read(part), parser=_PARSER)
    rels = _rels(zf, part)
    rows, images = [], {}
    # letterhead in the page headers
    for rel_type, header_part in rels.values():
        if rel_type.endswith("/header") and header_part in zf.namelist():
            header = etree.fromstring(zf.read(header_part), parser=_PARSER)
            _walk(header, _rels(zf, header_part), rows, {})
    seen = set()
    rows = [row for row in rows if not (tuple(row) in seen or seen.add(tuple(row)))]
    body = root.find(f"{W}body")
    if body is not None:
        _walk(body, rels, rows, images)
    rows = rows[:max_rows]
    width = min(max((len(row) for row in rows), default=0), max_columns)
    rows = [(row + [""] * width)[:width] for row in rows]
    return rows, {key: paths for key, paths in images.items() if key[0] < len(rows) and key[1] < width}
