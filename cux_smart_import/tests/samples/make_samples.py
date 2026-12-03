"""Build the sample files of the Smart Import tests.

The files imitate what customers and vendors really send: product catalogs
(Excel with pictures, WPS, Excel 365, CSV, Word, PDF price lists), customer
purchase orders (to become sales orders) and vendor quotations (to become
purchase orders), in Excel, Word and PDF.

Run it with the Odoo venv; the PDF files need wkhtmltopdf (path in the
WKHTMLTOPDF environment variable, default D:/wkhtmltopdf/bin/wkhtmltopdf.exe):

    python make_samples.py

The generated files are committed: the tests don't need this script.
"""

import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import fixtures  # noqa: E402

WKHTMLTOPDF = os.environ.get("WKHTMLTOPDF", r"D:\wkhtmltopdf\bin\wkhtmltopdf.exe")

# The products every sample refers to: (code, name, spec, unit, price, cost, category, color)
PRODUCTS = [
    ("FAS-M8-30", "六角螺栓", "M8×30 镀锌", "个", 0.35, 0.18, "实物", (200, 60, 60)),
    ("FAS-N-M8", "六角螺母", "M8", "个", 0.12, 0.05, "实物", (60, 90, 200)),
    ("FAS-W-M8", "平垫圈", "M8 不锈钢304", "个", 0.06, 0.02, "实物", (60, 160, 80)),
    ("TL-HD-01", "手电钻", "500W 220V", "台", 268.00, 150.00, "实物", (220, 150, 40)),
    ("TL-SD-06", "螺丝刀套装", "6件套", "套", 45.50, 22.00, "实物", (150, 70, 180)),
    ("EL-CB-25", "电缆", "BV 2.5mm²", "米", 3.20, 1.90, "实物", (90, 90, 90)),
    ("PK-BOX-L", "纸箱", "大号 60×40×40cm", "个", 6.80, 3.10, "实物", (180, 140, 100)),
]
BARCODES = ["6901234567892", "6901234567908", "6901234567915", "6901234567922",
            "6901234567939", "6901234567946", "6901234567953"]


def picture(color, label, size=96):
    from PIL import Image, ImageDraw  # noqa: PLC0415

    image = Image.new("RGB", (size, size), color)
    draw = ImageDraw.Draw(image)
    draw.rectangle([4, 4, size - 5, size - 5], outline=(255, 255, 255), width=3)
    draw.text((10, size // 2 - 6), label, fill=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def save(name, data):
    (HERE / name).write_bytes(data)
    print(f"{name}: {len(data)} bytes")


# ----------------------------------------------------------------------
# Products
# ----------------------------------------------------------------------

def p01_catalog_cn_floating():
    """Chinese catalog: company title, merged-looking title rows, floating
    pictures, numeric barcodes, units and categories in Chinese."""
    title = [["华东五金有限公司 产品目录（2026版）"], ["联系电话：021-55556666"], []]
    rows = [["序号", "产品图片", "产品名称", "产品编码", "条形码", "规格型号", "单位", "销售单价", "成本价", "产品类别", "备注"]]
    pictures = {}
    for index, (code, name, spec, unit, price, cost, categ, color) in enumerate(PRODUCTS):
        excel_row = len(title) + len(rows) + 1
        rows.append([index + 1, "", name, code, int(BARCODES[index]), spec, unit, price, cost, categ, ""])
        pictures[f"B{excel_row}"] = picture(color, code)
    save("p01_catalog_cn_floating.xlsx", fixtures.floating_xlsx(rows, pictures, title))


def p02_wps_multisheet():
    """WPS file: a notes sheet first, the products on the second sheet,
    pictures embedded in cells with DISPIMG."""
    import openpyxl  # noqa: PLC0415

    rows = [["商品编号", "商品名称", "图片", "零售价", "进价", "计量单位"]]
    pictures = {}
    for index, (code, name, _spec, unit, price, cost, _categ, color) in enumerate(PRODUCTS[:5]):
        pic_id = f"ID_{index:032X}"
        rows.append([code, name, f'=DISPIMG("{pic_id}",1)', price, cost, unit])
        pictures[pic_id] = picture(color, code)
    content = fixtures.wps_xlsx(rows, pictures)
    # add a first sheet with notes, and a hidden sheet, around the products
    book = openpyxl.load_workbook(io.BytesIO(content))
    notes = book.create_sheet("填写说明", 0)
    notes.append(["请在“产品清单”页填写，图片请使用“嵌入单元格”。"])
    hidden = book.create_sheet("隐藏数据")
    hidden.append(["不要导入", "x"])
    hidden.sheet_state = "hidden"
    book["Products"].title = "产品清单"
    buffer = io.BytesIO()
    book.save(buffer)
    # openpyxl keeps the DISPIMG formulas but drops the WPS picture parts:
    # put them back
    save("p02_wps_multisheet.xlsx", _copy_wps_parts(buffer.getvalue(), content))


def _copy_wps_parts(target, source):
    src = zipfile.ZipFile(io.BytesIO(source))
    dst = zipfile.ZipFile(io.BytesIO(target))
    extra = [n for n in src.namelist() if n.startswith("xl/media/") or "cellimages" in n]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        for name in dst.namelist():
            out.writestr(name, dst.read(name))
        for name in extra:
            if name not in dst.namelist():
                out.writestr(name, src.read(name))
    return buffer.getvalue()


def p03_excel365_english():
    """Excel 365 pictures placed in cells, English headers, prices as text
    with currency symbols, a Yes/No column."""
    rows = [["Item No.", "Description", "Photo", "Unit Price (USD)", "Cost", "UoM", "Can be Sold"]]
    pictures = {}
    for index, (code, name, spec, _unit, price, cost, _categ, color) in enumerate(PRODUCTS[3:6]):
        excel_row = len(rows) + 1
        rows.append([code, f"{name} {spec}", "x", f"$ {price:,.2f}", cost, "Units", "Yes" if index != 2 else "No"])
        pictures[f"C{excel_row}"] = picture(color, code)
    save("p03_excel365_english.xlsx", fixtures.excel365_xlsx(rows, pictures))


def p04_no_header():
    """No header row at all: code, name, price."""
    rows = [[code, name, price] for code, name, _s, _u, price, *_ in PRODUCTS[:4]]
    save("p04_no_header.xlsx", fixtures.floating_xlsx(rows, {}))


def p05_two_level_header():
    """Grouped header (merged cells above the real titles), an empty row in
    the middle, prices as text, and a total row."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "报价"
    sheet.append(["基本信息", "", "", "价格", ""])
    sheet.merge_cells("A1:C1")
    sheet.merge_cells("D1:E1")
    sheet.append(["货号", "品名", "规格", "单价", "成本"])
    for index, (code, name, spec, _u, price, cost, *_rest) in enumerate(PRODUCTS[:5]):
        if index == 2:
            sheet.append([])
        sheet.append([code, name, spec, f"¥{price:,.2f}", cost])
    sheet.append(["合计", "", "", "", ""])
    buffer = io.BytesIO()
    book.save(buffer)
    save("p05_two_level_header.xlsx", buffer.getvalue())


def p06_gbk_semicolon_csv():
    lines = ["编码;名称;售价;单位"]
    lines += [f"{code};{name};{price};{unit}" for code, name, _s, unit, price, *_ in PRODUCTS]
    save("p06_gbk_semicolon.csv", ("\r\n".join(lines) + "\r\n").encode("gb18030"))


def p07_several_pictures():
    """A main picture and two extra pictures per row (floating)."""
    rows = [["产品编码", "产品名称", "主图", "附图1", "附图2", "售价"]]
    pictures = {}
    for code, name, _s, _u, price, _c, _cat, color in PRODUCTS[:3]:
        excel_row = len(rows) + 1
        rows.append([code, name, "", "", "", price])
        for col, shade in zip("CDE", (1.0, 0.7, 0.4)):
            pictures[f"{col}{excel_row}"] = picture(tuple(int(c * shade) for c in color), code)
    save("p07_several_pictures.xlsx", fixtures.floating_xlsx(rows, pictures))


def p08_word_catalog():
    """Word catalog: a title paragraph and a table with a picture per row."""
    header = ["图片", "编码", "名称", "规格", "单价"]
    rows, images = [], {}
    for index, (code, name, spec, _u, price, _c, _cat, color) in enumerate(PRODUCTS[:4]):
        images[(index + 1, 0)] = picture(color, code)
        rows.append(["", code, name, spec, f"{price:.2f}"])
    save("p08_word_catalog.docx", docx(
        paragraphs_before=["华东五金有限公司", "产品目录 2026"],
        table=[header] + rows,
        images=images,
        paragraphs_after=["以上价格含13%增值税。"],
    ))


def p09_pdf_pricelist():
    """A vendor price list printed to PDF (bordered table, no pictures)."""
    body = "".join(
        f"<tr><td>{code}</td><td>{name}</td><td>{spec}</td><td>{unit}</td><td class='n'>{price:.2f}</td></tr>"
        for code, name, spec, unit, price, *_ in PRODUCTS
    )
    save("p09_pdf_pricelist.pdf", pdf(f"""
        <h2>华东五金有限公司 2026年价格表</h2>
        <p>生效日期：2026-12-01</p>
        <table class="grid"><tr><th>物料编码</th><th>物料名称</th><th>规格型号</th><th>单位</th><th>单价(元)</th></tr>{body}</table>
        <p>价格如有变动，以最新通知为准。</p>
    """))


# ----------------------------------------------------------------------
# Customer purchase orders (become sales orders)
# ----------------------------------------------------------------------

S_LINES = [(0, 1000), (1, 1000), (2, 2000), (3, 5)]


def s01_customer_po_xlsx():
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "采购订单"
    sheet.append(["上海某某贸易有限公司 采购订单"])
    sheet.merge_cells("A1:H1")
    sheet.append(["供应商：", "Company1", "", "订单号：", "PO-SH-20261120"])
    sheet.append(["客户：", "上海某某贸易有限公司", "", "下单日期：", "2026-11-20"])
    sheet.append(["交货日期：", "2026-12-05", "", "联系人：", "王经理 13800001111"])
    sheet.append([])
    sheet.append(["序号", "物料编码", "品名", "规格", "数量", "单位", "单价", "金额"])
    total = 0
    for number, (index, qty) in enumerate(S_LINES, start=1):
        code, name, spec, unit, price, *_ = PRODUCTS[index]
        sheet.append([number, code, name, spec, qty, unit, price, round(qty * price, 2)])
        total += qty * price
    sheet.append(["合计", "", "", "", "", "", "", round(total, 2)])
    sheet.append([])
    sheet.append(["备注：请随货附送货单，含税价。"])
    buffer = io.BytesIO()
    book.save(buffer)
    save("s01_customer_po.xlsx", buffer.getvalue())


def s02_customer_po_docx():
    header = ["序号", "物料编码", "品名", "规格", "数量", "单位", "单价", "金额"]
    rows, total = [], 0
    for number, (index, qty) in enumerate(S_LINES, start=1):
        code, name, spec, unit, price, *_ = PRODUCTS[index]
        rows.append([str(number), code, name, spec, f"{qty:,}", unit, f"{price:.2f}", f"{qty * price:,.2f}"])
        total += qty * price
    rows.append(["合计", "", "", "", "", "", "", f"{total:,.2f}"])
    save("s02_customer_po.docx", docx(
        paragraphs_before=[
            "上海某某贸易有限公司",
            "采购订单",
            "订单编号：PO-SH-20261121",
            "客户：上海某某贸易有限公司",
            "日期：2026年11月21日",
            "交货日期：2026年12月6日",
        ],
        table=[header] + rows,
        paragraphs_after=["备注：分两批送货。", "采购员：李四"],
    ))


def s03_customer_po_pdf_cn():
    body, total = "", 0
    for number, (index, qty) in enumerate(S_LINES, start=1):
        code, name, spec, unit, price, *_ = PRODUCTS[index]
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{name}</td><td>{spec}</td>"
                 f"<td class='n'>{qty:,}</td><td>{unit}</td><td class='n'>{price:.2f}</td>"
                 f"<td class='n'>{qty * price:,.2f}</td></tr>")
        total += qty * price
    save("s03_customer_po_cn.pdf", pdf(f"""
        <h2>上海某某贸易有限公司　采购订单</h2>
        <table class="plain"><tr><td>客户：上海某某贸易有限公司</td><td>订单号：PO-SH-20261122</td></tr>
        <tr><td>供应商：Company1</td><td>日期：2026-11-22</td></tr>
        <tr><td>交货日期：2026-12-08</td><td>付款方式：月结30天</td></tr></table>
        <table class="grid"><tr><th>序号</th><th>物料编码</th><th>品名</th><th>规格</th><th>数量</th><th>单位</th><th>单价</th><th>金额</th></tr>
        {body}<tr><td colspan="7">合计</td><td class='n'>{total:,.2f}</td></tr></table>
        <p>备注：请按时交货。</p>
    """))


def s04_customer_po_pdf_en():
    """English PO, table without borders, a description wrapping on two lines."""
    lines = [(3, 10, "Cordless drill 500W 220V with carrying case and two batteries, EU plug"),
             (4, 20, "Screwdriver set, 6 pieces"), (6, 100, "Carton box large 60x40x40cm")]
    body, total = "", 0
    for number, (index, qty, description) in enumerate(lines, start=1):
        code, _name, _spec, _unit, price, *_ = PRODUCTS[index]
        body += (f"<tr><td>{number}</td><td>{code}</td><td class='desc'>{description}</td>"
                 f"<td class='n'>{qty}</td><td class='n'>{price:,.2f}</td><td class='n'>{qty * price:,.2f}</td></tr>")
        total += qty * price
    save("s04_customer_po_en.pdf", pdf(f"""
        <h1>PURCHASE ORDER</h1>
        <p>PO Number: ACME-PO-7781<br/>PO Date: 2026-11-23<br/>Delivery Date: 2026-12-10</p>
        <p>Bill To: Acme Industrial Supply Co., Ltd.<br/>88 Harbour Road, Hong Kong</p>
        <p>Vendor: Company1</p>
        <table class="open"><tr><th>#</th><th>Item</th><th>Description</th><th>Qty</th><th>Unit Price</th><th>Amount</th></tr>
        {body}<tr><td></td><td></td><td>Total (USD)</td><td></td><td></td><td class='n'>{total:,.2f}</td></tr></table>
        <p>Payment terms: 30 days net.</p>
    """))


def s05_customer_po_pdf_multipage():
    """60 lines over two pages: the header row is printed again on page 2."""
    body = ""
    for number in range(1, 61):
        code, name, spec, unit, price, *_ = PRODUCTS[(number - 1) % len(PRODUCTS)]
        qty = number * 10
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{name}</td><td>{spec}</td>"
                 f"<td class='n'>{qty}</td><td>{unit}</td><td class='n'>{price:.2f}</td><td class='n'>{qty * price:.2f}</td></tr>")
    save("s05_customer_po_multipage.pdf", pdf(f"""
        <h2>上海某某贸易有限公司 采购订单（大批量）</h2>
        <p>客户：上海某某贸易有限公司　　订单号：PO-SH-20261130</p>
        <table class="grid"><thead><tr><th>序号</th><th>物料编码</th><th>品名</th><th>规格</th><th>数量</th><th>单位</th><th>单价</th><th>金额</th></tr></thead>
        <tbody>{body}</tbody></table>
    """))


def s06_unknown_customer_own_codes():
    """A new customer, with its own item codes: the products are found by
    their names only, the customer has to be chosen by hand."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["深圳新客户科技有限公司  订购单"])
    sheet.append(["订购方：深圳新客户科技有限公司", "", "", "单号：XK-0001"])
    sheet.append(["客户料号", "品名", "数量", "单价"])
    for index, qty in [(0, 300), (1, 300), (4, 2)]:
        _code, name, _spec, _unit, price, *_ = PRODUCTS[index]
        sheet.append([f"XK-{index + 100}", name, qty, price])
    buffer = io.BytesIO()
    book.save(buffer)
    save("s06_unknown_customer.xlsx", buffer.getvalue())


def s08_customer_po_english_xlsx():
    """English purchase order with other column titles than s04: "Part No.",
    "Q'ty", "UOM", "Unit Price (USD)", "Ext. Price"."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "PO"
    sheet.append(["PURCHASE ORDER"])
    sheet.append(["Sold To:", "Acme Industrial Supply Co., Ltd.", "", "Customer PO #:", "ACME-PO-7790"])
    sheet.append(["Order Date:", "Nov 28, 2026", "", "Requested Delivery Date:", "Dec 18, 2026"])
    sheet.append(["Ship To:", "88 Harbour Road, Hong Kong"])
    sheet.append([])
    sheet.append(["Line", "Part No.", "Item Description", "Q'ty", "UOM", "Unit Price (USD)", "Ext. Price"])
    total = 0
    for number, (index, qty, unit) in enumerate([(3, 12, "EA"), (4, 30, "PCS"), (6, 200, "pcs")], start=1):
        code, _name, _spec, _unit, price, *_ = PRODUCTS[index]
        sheet.append([number, code, f"{code} as per spec", qty, unit, price, round(qty * price, 2)])
        total += qty * price
    sheet.append(["", "", "", "", "", "TOTAL", round(total, 2)])
    sheet.append(["Remarks: partial shipment not allowed."])
    buffer = io.BytesIO()
    book.save(buffer)
    save("s08_customer_po_english.xlsx", buffer.getvalue())


def s09_customer_po_traditional_pdf():
    """Traditional Chinese (Taiwan): Traditional titles and labels, Minguo
    dates (115 = 2026), units 個 and 臺."""
    lines = [(0, 500, "個"), (1, 500, "個"), (3, 3, "臺")]
    body, total = "", 0
    for number, (index, qty, unit) in enumerate(lines, start=1):
        code, _name, _spec, _unit, price, *_ = PRODUCTS[index]
        name = {"FAS-M8-30": "六角螺絲", "FAS-N-M8": "六角螺帽", "TL-HD-01": "電鑽"}[code]
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{name}</td><td class='n'>{qty:,}</td><td>{unit}</td>"
                 f"<td class='n'>{price:.2f}</td><td class='n'>{qty * price:,.2f}</td></tr>")
        total += qty * price
    save("s09_customer_po_traditional.pdf", pdf(f"""
        <h2>上海某某貿易有限公司　採購訂單</h2>
        <table class="plain"><tr><td>客戶：上海某某貿易有限公司</td><td>訂單編號：TW-PO-1150088</td></tr>
        <tr><td>訂購日期：115年11月28日</td><td>交貨日期：民國115年12月15日</td></tr>
        <tr><td>統一編號：12345678</td><td>付款條件：月結30天</td></tr></table>
        <table class="grid"><tr><th>項次</th><th>料號</th><th>品名規格</th><th>數量</th><th>單位</th><th>單價</th><th>金額</th></tr>
        {body}<tr><td colspan="6">合計</td><td class='n'>{total:,.2f}</td></tr></table>
        <p>備註：請準時交貨。</p>
    """))


def p10_products_traditional():
    """Product list in Traditional Chinese, with a packaging unit (盒)."""
    rows = [["產品編號", "品名", "條碼", "單位", "售價", "類別"]]
    for code, name, unit in [("TW-SET-01", "螺絲刀套裝", "套"), ("TW-BOX-02", "墊圈", "盒"), ("TW-CAB-03", "電纜", "米")]:
        rows.append([code, name, "", unit, 10, "實物"])
    save("p10_products_traditional.xlsx", fixtures.floating_xlsx(rows, {}))


def s07_scanned_pdf():
    """A scan: a page with a picture of the order and no text at all."""
    from reportlab.lib.utils import ImageReader  # noqa: PLC0415
    from reportlab.pdfgen import canvas  # noqa: PLC0415

    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.drawImage(ImageReader(io.BytesIO(picture((240, 240, 240), "scan", 400))), 50, 300, 500, 500)
    page.save()
    save("s07_scanned.pdf", buffer.getvalue())


# ----------------------------------------------------------------------
# Vendor quotations (become purchase orders)
# ----------------------------------------------------------------------


def u04_tax_included_quote():
    """Prices with taxes included and a discount column: the total of the
    file does not match the order, which must be reported."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["华东五金有限公司 报价单（含税）"])
    sheet.append(["报价单号：HD-QT-0101", "", "交货日期：2026-12-20"])
    sheet.append(["物料编码", "品名", "数量", "含税单价", "折扣", "含税金额"])
    total = 0
    for index, qty, discount in [(3, 2, 0.05), (4, 10, 0)]:
        code, name, _spec, _unit, _price, cost, *_ = PRODUCTS[index]
        price = round(cost * 1.13, 2)
        amount = round(qty * price * (1 - discount), 2)
        sheet.append([code, name, qty, price, f"{discount:.0%}", amount])
        total += amount
    sheet.append(["", "", "", "", "价税合计", round(total, 2)])
    buffer = io.BytesIO()
    book.save(buffer)
    save("u04_tax_included.xlsx", buffer.getvalue())

U_LINES = [(0, 5000, "7天"), (1, 5000, "7天"), (5, 300, "15天")]


def u01_vendor_quote_xlsx():
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "报价单"
    sheet.append(["华东五金有限公司"])
    sheet.append(["报 价 单"])
    sheet.append(["致：Company1", "", "报价单号：HD-QT-0098"])
    sheet.append(["供应商：华东五金有限公司", "", "报价日期：2026/11/18"])
    sheet.append(["产品名称", "型号规格", "数量", "单位", "含税单价", "金额", "交期", "备注"])
    total = 0
    for index, qty, lead in U_LINES:
        code, name, spec, unit, price, cost, *_ = PRODUCTS[index]
        sheet.append([f"{name} {spec}", code, qty, unit, cost, round(qty * cost, 2), lead, ""])
        total += qty * cost
    sheet.append(["", "", "", "", "合计：", round(total, 2)])
    sheet.append(["以上报价含13%增值税，有效期30天。"])
    buffer = io.BytesIO()
    book.save(buffer)
    save("u01_vendor_quote.xlsx", buffer.getvalue())


def u02_vendor_quote_pdf():
    body, total = "", 0
    for number, (index, qty, lead) in enumerate(U_LINES, start=1):
        code, name, spec, unit, _price, cost, *_ = PRODUCTS[index]
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{name}</td><td>{spec}</td><td class='n'>{qty:,}</td>"
                 f"<td>{unit}</td><td class='n'>{cost:.2f}</td><td class='n'>{qty * cost:,.2f}</td><td>{lead}</td></tr>")
        total += qty * cost
    save("u02_vendor_quote.pdf", pdf(f"""
        <h2>华东五金有限公司</h2><h3>报价单</h3>
        <p>报价单号：HD-QT-0099　　报价日期：2026-11-19</p>
        <p>客户：Company1　　供应商：华东五金有限公司</p>
        <table class="grid"><tr><th>序号</th><th>物料编码</th><th>品名</th><th>规格</th><th>数量</th><th>单位</th><th>单价</th><th>金额</th><th>交期</th></tr>
        {body}<tr><td colspan="7">合计</td><td class='n'>{total:,.2f}</td><td></td></tr></table>
    """))


def u03_vendor_quote_docx():
    header = ["No.", "物料编码", "品名规格", "数量", "单价", "小计"]
    rows = []
    for number, (index, qty, _lead) in enumerate(U_LINES, start=1):
        code, name, spec, _unit, _price, cost, *_ = PRODUCTS[index]
        rows.append([str(number), code, f"{name}\n{spec}", str(qty), f"{cost:.2f}", f"{qty * cost:.2f}"])
    save("u03_vendor_quote.docx", docx(
        paragraphs_before=["华东五金有限公司 报价单", "报价单号：HD-QT-0100", "供应商：华东五金有限公司", "日期：2026-11-20"],
        table=[header] + rows,
        paragraphs_after=["交货期：收到订单后10天"],
    ))


# ----------------------------------------------------------------------
# Word and PDF writers
# ----------------------------------------------------------------------

PDF_CSS = """
body { font-family: "Microsoft YaHei", "SimHei", sans-serif; font-size: 12px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; }
table.grid td, table.grid th { border: 1px solid #444; padding: 3px 5px; }
table.open th { border-bottom: 1px solid #444; text-align: left; padding: 3px 5px; }
table.open td { padding: 3px 5px; }
table.plain td { padding: 2px 0; }
td.n { text-align: right; }
td.desc { width: 40%; }
thead { display: table-header-group; }
tr { page-break-inside: avoid; }
"""


def pdf(body):
    html = f'<html><head><meta charset="utf-8"><style>{PDF_CSS}</style></head><body>{body}</body></html>'
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in.html"), Path(folder, "out.pdf")
        source.write_text(html, encoding="utf-8")
        subprocess.run([WKHTMLTOPDF, "-q", "--encoding", "utf-8", str(source), str(target)], check=True)
        return target.read_bytes()


W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')


def _paragraph(text):
    runs = "<w:r><w:br/></w:r>".join(
        f'<w:r><w:t xml:space="preserve">{escape(part)}</w:t></w:r>' for part in text.split("\n")
    )
    return f"<w:p>{runs}</w:p>"


def _drawing(rid, index):
    emu = 640080
    return (
        f'<w:p><w:r><w:drawing><wp:inline><wp:extent cx="{emu}" cy="{emu}"/>'
        f'<wp:docPr id="{index}" name="Picture {index}"/>'
        f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{index}" name="image{index}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{emu}" cy="{emu}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        f'</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    )


def docx(paragraphs_before=(), table=(), images=None, paragraphs_after=()):
    """A minimal Word document: paragraphs, one table, pictures in cells
    (``images``: {(row, col): png bytes})."""
    images = images or {}
    rels, media = [], {}
    body = [_paragraph(text) for text in paragraphs_before]
    rows_xml = []
    for r, row in enumerate(table):
        cells = []
        for c, value in enumerate(row):
            content = _paragraph(value)
            if (r, c) in images:
                index = len(media) + 1
                rid = f"rIdImg{index}"
                media[f"word/media/image{index}.png"] = images[(r, c)]
                rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image{index}.png"/>')
                content = _drawing(rid, index)
            cells.append(f"<w:tc><w:tcPr><w:tcW w:w=\"1800\" w:type=\"dxa\"/></w:tcPr>{content}</w:tc>")
        rows_xml.append(f"<w:tr>{''.join(cells)}</w:tr>")
    if rows_xml:
        borders = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
                          for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
        body.append(f'<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>{borders}</w:tblBorders></w:tblPr>'
                    f'{"".join(rows_xml)}</w:tbl>')
    body += [_paragraph(text) for text in paragraphs_after]
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W_NS}><w:body>'
                f'{"".join(body)}<w:sectPr/></w:body></w:document>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>'))
        zf.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>'))
        zf.writestr("word/_rels/document.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{"".join(rels)}</Relationships>'))
        zf.writestr("word/document.xml", document)
        for name, data in media.items():
            zf.writestr(name, data)
    return buffer.getvalue()


if __name__ == "__main__":
    for builder in [
        p01_catalog_cn_floating, p02_wps_multisheet, p03_excel365_english, p04_no_header,
        p05_two_level_header, p06_gbk_semicolon_csv, p07_several_pictures, p08_word_catalog,
        p09_pdf_pricelist, s01_customer_po_xlsx, s02_customer_po_docx, s03_customer_po_pdf_cn,
        s04_customer_po_pdf_en, s05_customer_po_pdf_multipage, s06_unknown_customer_own_codes,
        s07_scanned_pdf, s08_customer_po_english_xlsx, s09_customer_po_traditional_pdf,
        p10_products_traditional, u01_vendor_quote_xlsx, u02_vendor_quote_pdf, u03_vendor_quote_docx,
        u04_tax_included_quote,
    ]:
        builder()
