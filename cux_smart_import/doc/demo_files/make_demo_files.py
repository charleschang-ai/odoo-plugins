"""Build the demo files for testing Smart Import by hand (see README.md).

Other products, customers and vendors than the test samples: importing the
product catalog first creates the products the orders refer to.

    python make_demo_files.py
"""

import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parent.parent / "tests" / "samples"
sys.path.insert(0, str(SAMPLES.parent))
sys.path.insert(0, str(SAMPLES))
import fixtures  # noqa: E402
from make_samples import docx, pdf, picture  # noqa: E402

# code, name, spec, unit, price, cost, color
PRODUCTS = [
    ("DEMO-CUP-01", "陶瓷马克杯", "350ml 白色", "个", 18.00, 7.50, (230, 120, 60)),
    ("DEMO-BTL-02", "不锈钢保温杯", "500ml", "个", 59.00, 28.00, (70, 110, 170)),
    ("DEMO-NB-A5", "笔记本", "A5 80页", "本", 6.50, 2.20, (60, 150, 90)),
    ("DEMO-PEN-BK", "中性笔", "0.5mm 黑色", "支", 1.20, 0.35, (40, 40, 40)),
    ("DEMO-BAG-CT", "帆布袋", "38×42cm", "个", 15.00, 6.00, (190, 170, 120)),
    ("DEMO-USB-32", "U盘", "32GB USB3.0", "个", 39.00, 21.00, (150, 60, 160)),
    ("DEMO-TAPE-48", "封箱胶带", "48mm×100m", "卷", 4.50, 1.80, (200, 180, 60)),
    ("DEMO-CABLE-C", "数据线", "Type-C 1米", "条", 12.00, 4.60, (90, 90, 200)),
]
BARCODES = ["6923450600017", "6923450600024", "6923450600031", "6923450600048",
            "6923450600055", "6923450600062", "6923450600079", "6923450600086"]
CUSTOMER = "上海演示贸易有限公司"
CUSTOMER_EN = "Demo Trading Ltd."
# Traditional Chinese name of a Taiwan customer
CUSTOMER_TW = "台北演示貿易股份有限公司"
VENDOR = "义乌演示文具有限公司"


OLD_NAMES = [
    "01_产品目录_带图片.xlsx", "02_商品清单_WPS嵌入图片.xlsx", "03_产品目录.docx", "04_供应商价格表.pdf",
    "05_客户订货单.xlsx", "06_客户采购合同.docx", "07_客户采购单.pdf", "08_Customer_PO_English.pdf",
    "09_供应商报价单_含税.xlsx", "10_供应商报价单.pdf", "11_供应商报价单.docx", "12_扫描件_应提示无法读取.pdf",
]


def save(name, data):
    (HERE / name).write_bytes(data)
    print(f"{name}: {len(data)} bytes")


def book_bytes(book):
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# ----------------------------------------------------------------------
# Products
# ----------------------------------------------------------------------

def product_catalog():
    title = [[f"{VENDOR} 2027年产品目录"], ["联系电话：0579-85550000　　更新日期：2026-11-27"], []]
    rows = [["序号", "图片", "商品名称", "商品编码", "条码", "规格", "单位", "零售价", "进价", "分类"]]
    pictures = {}
    for index, (code, name, spec, unit, price, cost, color) in enumerate(PRODUCTS):
        excel_row = len(title) + len(rows) + 1
        rows.append([index + 1, "", name, code, int(BARCODES[index]), spec, unit, price, cost, "实物"])
        pictures[f"B{excel_row}"] = picture(color, code[5:])
    save("产品_01_产品目录_带图片.xlsx", fixtures.floating_xlsx(rows, pictures, title))


def product_wps():
    import openpyxl  # noqa: PLC0415

    rows = [["货号", "品名", "图片", "售价", "单位"]]
    pictures = {}
    for index, (code, name, _spec, unit, price, _cost, color) in enumerate(PRODUCTS[:4]):
        pic_id = f"ID_DEMO{index:027X}"
        rows.append([code, name, f'=DISPIMG("{pic_id}",1)', price, unit])
        pictures[pic_id] = picture(tuple(min(255, c + 40) for c in color), code[5:])
    content = fixtures.wps_xlsx(rows, pictures)
    book = openpyxl.load_workbook(io.BytesIO(content))
    notes = book.create_sheet("说明", 0)
    notes.append(["本表用 WPS 填写，图片为“嵌入单元格”。商品在第二页。"])
    book["Products"].title = "商品"
    from make_samples import _copy_wps_parts  # noqa: PLC0415
    save("产品_02_商品清单_WPS嵌入图片.xlsx", _copy_wps_parts(book_bytes(book), content))


def product_word():
    header = ["图片", "编码", "名称", "规格", "建议售价"]
    rows, images = [], {}
    for index, (code, name, spec, _unit, price, _cost, color) in enumerate(PRODUCTS[4:]):
        images[(index + 1, 0)] = picture(color, code[5:])
        rows.append(["", code, name, spec, f"{price:.2f}"])
    save("产品_03_产品目录.docx", docx(
        paragraphs_before=[VENDOR, "新品目录（第二批）"],
        table=[header] + rows,
        images=images,
        paragraphs_after=["以上价格为建议零售价。"],
    ))


def product_pdf():
    body = "".join(
        f"<tr><td>{code}</td><td>{name}</td><td>{spec}</td><td>{unit}</td><td class='n'>{cost:.2f}</td></tr>"
        for code, name, spec, unit, _price, cost, _color in PRODUCTS
    )
    save("产品_04_供应商价格表.pdf", pdf(f"""
        <h2>{VENDOR} 出厂价格表</h2>
        <p>生效日期：2027-01-01</p>
        <table class="grid"><tr><th>物料编码</th><th>物料名称</th><th>规格型号</th><th>单位</th><th>出厂价(元)</th></tr>{body}</table>
        <p>以上价格不含运费。</p>
    """))


# ----------------------------------------------------------------------
# Customer purchase orders -> sales orders
# ----------------------------------------------------------------------

SALE_LINES = [(0, 200), (1, 50), (2, 500), (3, 1000), (6, 120)]


def sale_xlsx():
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "订货单"
    sheet.append([f"{CUSTOMER} 订货单"])
    sheet.merge_cells("A1:H1")
    sheet.append(["客户：", CUSTOMER, "", "订单编号：", "DM-SO-0001"])
    sheet.append(["下单日期：", "2026-11-28", "", "要求交期：", "2026-12-12"])
    sheet.append(["收货地址：", "上海市浦东新区演示路 100 号", "", "联系人：", "陈小姐 13900002222"])
    sheet.append([])
    sheet.append(["行号", "商品编码", "商品名称", "规格", "订购数量", "单位", "单价", "金额"])
    total = 0
    for number, (index, qty) in enumerate(SALE_LINES, start=1):
        code, name, spec, unit, price, *_ = PRODUCTS[index]
        sheet.append([number, code, name, spec, qty, unit, price, round(qty * price, 2)])
        total += qty * price
    sheet.append(["合计", "", "", "", "", "", "", round(total, 2)])
    sheet.append([])
    sheet.append(["备注：请于交期前送达，送货时附送货单。"])
    save("销售_05_客户订货单.xlsx", book_bytes(book))


def sale_docx():
    header = ["序号", "物料编码", "品名", "数量", "单位", "单价", "金额"]
    lines = [(4, 300), (5, 40), (7, 150)]
    rows, total = [], 0
    for number, (index, qty) in enumerate(lines, start=1):
        code, name, _spec, unit, price, *_ = PRODUCTS[index]
        rows.append([str(number), code, name, f"{qty:,}", unit, f"{price:.2f}", f"{qty * price:,.2f}"])
        total += qty * price
    rows.append(["合计", "", "", "", "", "", f"{total:,.2f}"])
    save("销售_06_客户采购合同.docx", docx(
        paragraphs_before=[
            "采购合同",
            "合同编号：DM-HT-2026-118",
            f"甲方（需方）：{CUSTOMER}",
            "乙方（供方）：Company1",
            "签订日期：2026年11月29日",
            "交货日期：2026年12月20日",
        ],
        table=[header] + rows,
        paragraphs_after=["付款方式：货到30天付款。", "本合同一式两份。"],
    ))


def sale_pdf_cn():
    lines = [(0, 100), (3, 2000), (7, 80)]
    body, total = "", 0
    for number, (index, qty) in enumerate(lines, start=1):
        code, name, spec, unit, price, *_ = PRODUCTS[index]
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{name}</td><td>{spec}</td>"
                 f"<td class='n'>{qty:,}</td><td>{unit}</td><td class='n'>{price:.2f}</td>"
                 f"<td class='n'>{qty * price:,.2f}</td></tr>")
        total += qty * price
    save("销售_07_客户采购单.pdf", pdf(f"""
        <h2>{CUSTOMER}　采购订单</h2>
        <table class="plain"><tr><td>客户：{CUSTOMER}</td><td>订单号：DM-PO-20261130</td></tr>
        <tr><td>供应商：Company1</td><td>日期：2026-11-30</td></tr>
        <tr><td>交货日期：2026-12-15</td><td>付款方式：月结60天</td></tr></table>
        <table class="grid"><tr><th>序号</th><th>物料编码</th><th>品名</th><th>规格</th><th>数量</th><th>单位</th><th>单价</th><th>金额</th></tr>
        {body}<tr><td colspan="7">合计</td><td class='n'>{total:,.2f}</td></tr></table>
        <p>备注：发票随货寄出。</p>
    """))


def sale_pdf_en():
    lines = [(1, 24, "Stainless steel vacuum bottle 500ml, gift box, laser logo on the side as per artwork"),
             (5, 100, "USB flash drive 32GB"), (4, 60, "Canvas tote bag 38x42cm")]
    body, total = "", 0
    for number, (index, qty, description) in enumerate(lines, start=1):
        code, *_rest = PRODUCTS[index]
        price = PRODUCTS[index][4]
        body += (f"<tr><td>{number}</td><td>{code}</td><td class='desc'>{description}</td>"
                 f"<td class='n'>{qty}</td><td class='n'>{price:,.2f}</td><td class='n'>{qty * price:,.2f}</td></tr>")
        total += qty * price
    save("销售_08_Customer_PO_English.pdf", pdf(f"""
        <h1>PURCHASE ORDER</h1>
        <p>PO Number: DT-7702<br/>PO Date: 2026-12-01<br/>Delivery Date: 2026-12-18</p>
        <p>Bill To: {CUSTOMER_EN}<br/>Unit 5, 12 Demo Street, Kowloon</p>
        <table class="open"><tr><th>#</th><th>Item</th><th>Description</th><th>Qty</th><th>Unit Price</th><th>Amount</th></tr>
        {body}<tr><td></td><td></td><td>Total</td><td></td><td></td><td class='n'>{total:,.2f}</td></tr></table>
        <p>Remarks: please ship by sea.</p>
    """))


def sale_xlsx_english():
    """English order of a Hong Kong customer, other column titles."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Order"
    sheet.append(["PURCHASE ORDER"])
    sheet.append(["Sold To:", CUSTOMER_EN, "", "Customer PO #:", "DT-7710"])
    sheet.append(["Order Date:", "Dec 2, 2026", "", "Requested Delivery Date:", "Dec 22, 2026"])
    sheet.append(["Ship To:", "Unit 5, 12 Demo Street, Kowloon"])
    sheet.append([])
    sheet.append(["Line", "Part No.", "Item Description", "Q'ty", "UOM", "Unit Price (USD)", "Ext. Price"])
    total = 0
    for number, (index, qty, unit) in enumerate([(0, 48, "PCS"), (5, 20, "EA"), (7, 100, "pcs")], start=1):
        code, name, spec, _unit, price, *_ = PRODUCTS[index]
        sheet.append([number, code, f"{code} {spec}", qty, unit, price, round(qty * price, 2)])
        total += qty * price
    sheet.append(["", "", "", "", "", "TOTAL", round(total, 2)])
    sheet.append(["Remarks: partial shipment not allowed."])
    save("销售_13_Customer_PO_English.xlsx", book_bytes(book))


def sale_pdf_traditional():
    """Order of a Taiwan customer: Traditional Chinese, Minguo dates."""
    lines = [(0, 60, "個"), (2, 300, "本"), (6, 48, "卷")]
    names = {"DEMO-CUP-01": "陶瓷馬克杯", "DEMO-NB-A5": "筆記本", "DEMO-TAPE-48": "封箱膠帶"}
    body, total = "", 0
    for number, (index, qty, unit) in enumerate(lines, start=1):
        code, _name, spec, _unit, price, *_ = PRODUCTS[index]
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{names[code]}</td><td class='n'>{qty:,}</td>"
                 f"<td>{unit}</td><td class='n'>{price:.2f}</td><td class='n'>{qty * price:,.2f}</td></tr>")
        total += qty * price
    save("销售_14_台灣客戶採購單_繁體.pdf", pdf(f"""
        <h2>{CUSTOMER_TW}　採購訂單</h2>
        <table class="plain"><tr><td>客戶：{CUSTOMER_TW}</td><td>訂單編號：TW-DM-1150120</td></tr>
        <tr><td>訂購日期：115年12月3日</td><td>交貨日期：民國115年12月24日</td></tr>
        <tr><td>統一編號：87654321</td><td>付款條件：月結60天</td></tr></table>
        <table class="grid"><tr><th>項次</th><th>料號</th><th>品名</th><th>數量</th><th>單位</th><th>單價</th><th>金額</th></tr>
        {body}<tr><td colspan="6">合計</td><td class='n'>{total:,.2f}</td></tr></table>
        <p>備註：請附出貨單。</p>
    """))


# ----------------------------------------------------------------------
# Vendor quotations -> purchase orders
# ----------------------------------------------------------------------

def purchase_xlsx():
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "报价"
    sheet.append([VENDOR])
    sheet.append(["报 价 单"])
    sheet.append(["致：Company1", "", "报价单号：YW-QT-3301"])
    sheet.append([f"供应商：{VENDOR}", "", "报价日期：2026/11/26"])
    sheet.append(["品名规格", "货号", "数量", "单位", "含税单价", "金额", "交期"])
    total = 0
    for index, qty, lead in [(2, 2000, "5天"), (3, 5000, "5天"), (6, 600, "10天")]:
        code, name, spec, unit, _price, cost, _color = PRODUCTS[index]
        price = round(cost * 1.13, 2)
        sheet.append([f"{name} {spec}", code, qty, unit, price, round(qty * price, 2), lead])
        total += qty * price
    sheet.append(["", "", "", "", "价税合计", round(total, 2)])
    sheet.append(["以上报价含13%增值税，有效期15天。"])
    save("采购_09_供应商报价单_含税.xlsx", book_bytes(book))


def purchase_pdf():
    lines = [(0, 500), (1, 200), (7, 1000)]
    body, total = "", 0
    for number, (index, qty) in enumerate(lines, start=1):
        code, name, spec, unit, _price, cost, _color = PRODUCTS[index]
        body += (f"<tr><td>{number}</td><td>{code}</td><td>{name}</td><td>{spec}</td><td class='n'>{qty:,}</td>"
                 f"<td>{unit}</td><td class='n'>{cost:.2f}</td><td class='n'>{qty * cost:,.2f}</td></tr>")
        total += qty * cost
    save("采购_10_供应商报价单.pdf", pdf(f"""
        <h2>{VENDOR}</h2><h3>报价单</h3>
        <p>报价单号：YW-QT-3302　　报价日期：2026-11-27</p>
        <p>客户：Company1　　交货日期：2026-12-10</p>
        <table class="grid"><tr><th>序号</th><th>物料编码</th><th>品名</th><th>规格</th><th>数量</th><th>单位</th><th>单价</th><th>金额</th></tr>
        {body}<tr><td colspan="7">合计</td><td class='n'>{total:,.2f}</td></tr></table>
    """))


def purchase_docx():
    header = ["No.", "物料编码", "品名规格", "数量", "单价", "小计"]
    rows = []
    for number, (index, qty) in enumerate([(4, 400), (5, 100)], start=1):
        code, name, spec, _unit, _price, cost, _color = PRODUCTS[index]
        rows.append([str(number), code, f"{name}\n{spec}", str(qty), f"{cost:.2f}", f"{qty * cost:.2f}"])
    save("采购_11_供应商报价单.docx", docx(
        paragraphs_before=[f"{VENDOR} 报价单", "报价单号：YW-QT-3303", f"供应商：{VENDOR}", "日期：2026-11-28"],
        table=[header] + rows,
        paragraphs_after=["交货期：收到订单后7天"],
    ))


def scanned_pdf():
    from reportlab.lib.utils import ImageReader  # noqa: PLC0415
    from reportlab.pdfgen import canvas  # noqa: PLC0415

    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.drawImage(ImageReader(io.BytesIO(picture((235, 235, 235), "scan", 400))), 50, 300, 500, 500)
    page.save()
    save("异常_12_扫描件_应提示无法读取.pdf", buffer.getvalue())


if __name__ == "__main__":
    # only the files of the previous version of this script, by their exact
    # names: never other files of the folder (files of the tester), and not
    # a file open in Excel
    for name in OLD_NAMES:
        try:
            (HERE / name).unlink(missing_ok=True)
        except PermissionError:
            print(f"{name}: open in another program, not deleted")
    for builder in [product_catalog, product_wps, product_word, product_pdf, sale_xlsx, sale_docx,
                    sale_pdf_cn, sale_pdf_en, sale_xlsx_english, sale_pdf_traditional, purchase_xlsx,
                    purchase_pdf, purchase_docx, scanned_pdf]:
        builder()
