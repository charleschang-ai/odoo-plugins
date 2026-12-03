"""Spreadsheet files built in memory for the tests.

Each builder returns the bytes of an ``.xlsx`` file holding pictures in one of
the three ways a spreadsheet program stores them (see ``tools/spreadsheet``).
"""

import io
import re
import zipfile

PIC_NS = (
    'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)
RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
IMAGE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"


def png(color=(255, 0, 0), size=(8, 8)):
    from PIL import Image  # noqa: PLC0415

    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _workbook(rows, title_rows=()):
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Products"
    for row in list(title_rows) + list(rows):
        sheet.append(list(row))
    return book, sheet


def _save(book):
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _rewrite(content, replace=None, add=None):
    """Copy a zip, editing some parts (``{name: function(text) -> text}``)
    and adding others (``{name: bytes}``)."""
    source = zipfile.ZipFile(io.BytesIO(content))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if replace and info.filename in replace:
                data = replace[info.filename](data.decode()).encode()
            target.writestr(info.filename, data)
        for name, data in (add or {}).items():
            target.writestr(name, data)
    return buffer.getvalue()


def floating_xlsx(rows, pictures, title_rows=()):
    """Floating pictures: ``pictures`` is ``{"C2": png bytes}``."""
    from openpyxl.drawing.image import Image as XLImage  # noqa: PLC0415

    book, sheet = _workbook(rows, title_rows)
    for anchor, data in pictures.items():
        image = XLImage(io.BytesIO(data))
        sheet.add_image(image, anchor)
    return _save(book)


def wps_xlsx(rows, pictures, title_rows=()):
    """WPS pictures embedded in cells: cells hold ``=DISPIMG("<id>",1)`` and
    ``pictures`` is ``{"<id>": png bytes}``."""
    book, _sheet = _workbook(rows, title_rows)
    content = _save(book)
    cells, rels, media = [], [], {}
    for index, (pic_id, data) in enumerate(pictures.items(), start=1):
        cells.append(
            f'<etc:cellImage><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{index + 1}" name="{pic_id}"/>'
            f'<xdr:cNvPicPr/></xdr:nvPicPr><xdr:blipFill><a:blip r:embed="rId{index}"/>'
            f'</xdr:blipFill><xdr:spPr/></xdr:pic></etc:cellImage>'
        )
        rels.append(f'<Relationship Id="rId{index}" Type="{IMAGE_REL}" Target="media/wps{index}.png"/>')
        media[f"xl/media/wps{index}.png"] = data
    add = {
        "xl/cellimages.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><etc:cellImages {PIC_NS} '
            f'xmlns:etc="http://www.wps.cn/officeDocument/2017/etCustomData">{"".join(cells)}</etc:cellImages>'
        ).encode(),
        "xl/_rels/cellimages.xml.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{RELS_NS}">{"".join(rels)}</Relationships>'
        ).encode(),
        **media,
    }
    return _rewrite(content, add=add)


def excel365_xlsx(rows, pictures, title_rows=()):
    """Excel 365 "place in cell" pictures: ``pictures`` is ``{"C2": png bytes}``;
    the cells are written as ``#VALUE!`` errors with a ``vm`` attribute."""
    book, _sheet = _workbook(rows, title_rows)
    content = _save(book)
    refs = list(pictures)

    def edit_sheet(text):
        for vm, ref in enumerate(refs, start=1):
            cell = f'<c r="{ref}" t="e" vm="{vm}"><v>#VALUE!</v></c>'
            text, count = re.subn(rf'<c r="{ref}"[^>]*?(/>|>.*?</c>)', cell, text, flags=re.S)
            if not count:
                raise ValueError(f"cell {ref} must hold a placeholder value")
        return text

    rvs = "".join(f'<rv s="0"><v>{i}</v><v>5</v></rv>' for i in range(len(refs)))
    rel_items = "".join(f'<rel r:id="rId{i + 1}"/>' for i in range(len(refs)))
    rel_targets = "".join(
        f'<Relationship Id="rId{i + 1}" Type="{IMAGE_REL}" Target="../media/rich{i + 1}.png"/>'
        for i in range(len(refs))
    )
    future = "".join(
        f'<bk><extLst><ext uri="{{3e2802c4-a4d2-4d8b-9148-e3be6c30e623}}">'
        f'<xlrd:rvb i="{i}"/></ext></extLst></bk>' for i in range(len(refs))
    )
    values = "".join(f'<bk><rc t="1" v="{i}"/></bk>' for i in range(len(refs)))
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    add = {
        "xl/metadata.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><metadata xmlns="{main}" '
            f'xmlns:xlrd="http://schemas.microsoft.com/office/spreadsheetml/2017/richdata">'
            f'<metadataTypes count="1"><metadataType name="XLRICHVALUE" minSupportedVersion="120000"/>'
            f'</metadataTypes><futureMetadata name="XLRICHVALUE" count="{len(refs)}">{future}</futureMetadata>'
            f'<valueMetadata count="{len(refs)}">{values}</valueMetadata></metadata>'
        ).encode(),
        "xl/richData/rdrichvaluestructure.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><rvStructures '
            'xmlns="http://schemas.microsoft.com/office/spreadsheetml/2017/richdata" count="1">'
            '<s t="_localImage"><k n="_rvRel:LocalImageIdentifier" t="i"/><k n="CalcOrigin" t="i"/></s>'
            '</rvStructures>'
        ).encode(),
        "xl/richData/rdrichvalue.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><rvData '
            f'xmlns="http://schemas.microsoft.com/office/spreadsheetml/2017/richdata" count="{len(refs)}">'
            f'{rvs}</rvData>'
        ).encode(),
        "xl/richData/richValueRel.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><richValueRels '
            'xmlns="http://schemas.microsoft.com/office/spreadsheetml/2022/richvaluerel" '
            f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">{rel_items}'
            '</richValueRels>'
        ).encode(),
        "xl/richData/_rels/richValueRel.xml.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{RELS_NS}">{rel_targets}</Relationships>'
        ).encode(),
        **{f"xl/media/rich{i + 1}.png": data for i, data in enumerate(pictures.values())},
    }
    return _rewrite(content, replace={"xl/worksheets/sheet1.xml": edit_sheet}, add=add)
