import io
import zipfile

import xlsxwriter
from PIL import Image


def png_bytes(color=(68, 114, 196)):
    stream = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(stream, format="PNG")
    return stream.getvalue()


def make_xlsx(with_image=False, with_comment=False):
    """A small workbook written like Excel does (shared strings, relative paths)."""
    stream = io.BytesIO()
    workbook = xlsxwriter.Workbook(stream, {"in_memory": True})
    sheet = workbook.add_worksheet("报价")
    sheet.write_row(0, 0, ["编码", "品名", "数量"])
    sheet.write_string(1, 0, "0012193038")
    sheet.write_string(1, 1, "螺丝M6")
    sheet.write_number(1, 2, 120)
    if with_image:
        sheet.insert_image("E2", "pic.png", {"image_data": io.BytesIO(png_bytes())})
    if with_comment:
        sheet.write_comment("B2", "常用规格")
    workbook.close()
    return stream.getvalue()


def rezip(raw, replace, add=None):
    """Copy an xlsx package, replacing the text of some parts with
    ``replace[path](text)`` and adding the parts of ``add``."""
    source = zipfile.ZipFile(io.BytesIO(raw))
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            data = source.read(name)
            if name in replace:
                data = replace[name](data.decode()).encode()
            target.writestr(name, data)
        for name, data in (add or {}).items():
            target.writestr(name, data)
    return stream.getvalue()


WPS_NS = ('xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:etc="http://www.wps.cn/officeDocument/2017/etCustomData"')


def make_wps_xlsx(media_name="image1.png"):
    """A workbook saved like WPS does with a picture embedded in cell B2
    (=DISPIMG), a DISPIMG inside a longer formula in C2 and an unknown picture in D2."""
    stream = io.BytesIO()
    workbook = xlsxwriter.Workbook(stream, {"in_memory": True})
    sheet = workbook.add_worksheet("商品")
    sheet.write_row(0, 0, ["货号", "图片", "图片2", "图片3"])
    sheet.write_string(1, 0, "A01")
    sheet.write_formula(1, 1, "=1")
    sheet.write_formula(1, 2, "=2")
    sheet.write_formula(1, 3, "=3")
    sheet.set_column(1, 1, 20)
    sheet.set_row(1, 60)
    workbook.close()
    dispimg = '_xlfn.DISPIMG(&quot;ID_TEST&quot;,1)'
    cell_images = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><etc:cellImages {WPS_NS}><etc:cellImage><xdr:pic>'
        '<xdr:nvPicPr><xdr:cNvPr id="2" name="ID_TEST"/><xdr:cNvPicPr/></xdr:nvPicPr>'
        '<xdr:blipFill><a:blip r:embed="rId1"/></xdr:blipFill>'
        '<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1905000" cy="952500"/></a:xfrm></xdr:spPr>'
        "</xdr:pic></etc:cellImage></etc:cellImages>"
    )
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
            f'Target="media/{media_name}"/></Relationships>')
    return rezip(stream.getvalue(), {
        "xl/worksheets/sheet1.xml": lambda text: text
            .replace("<f>1</f>", f"<f>{dispimg}</f>").replace('<c r="B2"', '<c r="B2" t="str"')
            .replace("<f>2</f>", f"<f>IF(A2=&quot;A01&quot;,{dispimg},&quot;&quot;)</f>")
            .replace("<f>3</f>", "<f>_xlfn.DISPIMG(&quot;ID_MISSING&quot;,1)</f>"),
        "[Content_Types].xml": lambda text: text.replace(
            "</Types>", '<Default Extension="png" ContentType="image/png"/>'
                        '<Override PartName="/xl/cellimages.xml" ContentType="application/vnd.wps-officedocument.cellimage+xml"/></Types>'),
        "xl/_rels/workbook.xml.rels": lambda text: text.replace(
            "</Relationships>", '<Relationship Id="rId99" Type="http://www.wps.cn/officeDocument/2020/cellImage" '
                                'Target="cellimages.xml"/></Relationships>'),
    }, add={
        "xl/cellimages.xml": cell_images,
        "xl/_rels/cellimages.xml.rels": rels,
        f"xl/media/{media_name}": png_bytes(),
    })


def xlsx_parts_as_files(raw):
    """The ``files`` list ``model.exportXLSX()`` would send, from a package."""
    package = zipfile.ZipFile(io.BytesIO(raw))
    return [
        {"path": name, "content": package.read(name).decode()}
        for name in package.namelist()
        if name.endswith((".xml", ".rels"))
    ]
