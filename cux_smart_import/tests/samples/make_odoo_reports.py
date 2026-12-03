# Standard Odoo reports as sample files: the quotation and the purchase order
# of Odoo, printed in English and in Chinese, as a customer or a vendor that
# uses Odoo sends them.
#
# Run in an Odoo shell on a database with sale and purchase installed, with a
# server running on the same database (wkhtmltopdf loads the style sheets):
#
#     odoo-bin shell -d <db> --no-http < make_odoo_reports.py
#
# Environment: REPORT_URL (default http://127.0.0.1:8099), OUT (default: this
# folder). Nothing is committed: the records are made in a savepoint.
#
# o1_quotation_<lang>.pdf       our quotation to a customer        -> Sales
# o2_vendor_quotation_<lang>.pdf a vendor's quotation to us          -> Purchase
# o3_customer_po_<lang>.pdf     a customer's purchase order to us  -> Sales
# o4_rfq_<lang>.pdf             our request for quotation          -> Purchase
import datetime
import os
from pathlib import Path

OUT = Path(os.environ.get("OUT") or r"D:\odoo_project\odoo20\custom\odoo-business\cux_smart_import\tests\samples")
REPORT_URL = os.environ.get("REPORT_URL", "http://127.0.0.1:8099")
CUSTOMER = {"en_US": "Acme Industrial Supply Co., Ltd.", "zh_CN": "\u4e0a\u6d77\u67d0\u67d0\u8d38\u6613\u6709\u9650\u516c\u53f8"}
VENDOR = {"en_US": "Acme Industrial Supply Co., Ltd.", "zh_CN": "\u534e\u4e1c\u4e94\u91d1\u6709\u9650\u516c\u53f8"}
LINES = [("FAS-M8-30", 1000, 0.35), ("TL-HD-01", 5, 268.0), ("PK-BOX-L", 100, 6.8)]

company = env.company
own_name = company.name
Partner = env["res.partner"]
Report = env["ir.actions.report"]
products = {
    code: env["product.product"].search([("default_code", "=", code)], limit=1) for code, _q, _p in LINES
}
assert all(products.values()), "the sample products are missing: run the tests once"
term = env["account.payment.term"].search([]).filtered(
    lambda t: len(t.line_ids) == 1 and t.line_ids.nb_days == 30
)[:1]
incoterm = env["account.incoterms"].search([("code", "=", "FOB")], limit=1)
seller = env["res.users"].search([("share", "=", False), ("id", "!=", 1)], limit=1) or env.user


def partner(name, lang):
    record = Partner.search([("name", "=", name)], limit=1) or Partner.create({"name": name, "is_company": True})
    record.write({
        "lang": lang, "street": "88 Industrial Road", "city": "Shanghai", "zip": "200000",
        "country_id": env.ref("base.cn").id, "vat": False,
    })
    return record


def render(report, record, name):
    content, _type = Report.with_context(lang=record.partner_id.lang)._render_qweb_pdf(report, record.ids)
    (OUT / name).write_bytes(content)
    print("written", name, len(content), flush=True)


for lang in ("en_US", "zh_CN"):
    env.cr.execute("SAVEPOINT odoo_reports")
    try:
        env["ir.config_parameter"].sudo().set_str("report.url", REPORT_URL)
        # --- our documents -------------------------------------------------
        customer = partner(CUSTOMER[lang], lang)
        order = env["sale.order"].create({
            "partner_id": customer.id,
            "date_order": datetime.datetime(2026, 11, 20, 3, 0),
            "validity_date": datetime.date(2026, 12, 20),
            "client_order_ref": "PO-SH-7788",
            "payment_term_id": term.id,
            "user_id": seller.id,
            "order_line": [(0, 0, {
                "product_id": products[code].id, "product_uom_qty": qty, "price_unit": price,
            }) for code, qty, price in LINES],
        })
        if "incoterm" in order._fields and incoterm:
            order.incoterm = incoterm
        render("sale.report_saleorder", order, f"o1_quotation_{lang}.pdf")
        vendor = partner(VENDOR[lang] if VENDOR[lang] != CUSTOMER[lang] else VENDOR[lang], lang)
        rfq = env["purchase.order"].create({
            "partner_id": vendor.id,
            "date_order": datetime.datetime(2026, 12, 1, 3, 0),
            "partner_ref": "QT-2026-118",
            "payment_term_id": term.id,
            "user_id": seller.id,
            "order_line": [(0, 0, {
                "product_id": products[code].id, "product_qty": qty, "price_unit": price,
                "date_planned": datetime.datetime(2026, 12, 10, 3, 0),
            }) for code, qty, price in LINES],
        })
        render("purchase.report_purchasequotation", rfq, f"o4_rfq_{lang}.pdf")
        # --- the documents of the other party: it is the company that prints
        # them, and we are its customer or its vendor -----------------------
        us = partner("Temporary Us", lang)
        company.partner_id.name = VENDOR[lang]
        company.name = VENDOR[lang]
        us.name = own_name
        order2 = order.copy({"partner_id": us.id, "partner_invoice_id": us.id, "partner_shipping_id": us.id,
                             "validity_date": datetime.date(2026, 12, 20), "client_order_ref": False})
        order2.date_order = datetime.datetime(2026, 11, 20, 3, 0)
        render("sale.report_saleorder", order2, f"o2_vendor_quotation_{lang}.pdf")
        company.partner_id.name = CUSTOMER[lang]
        company.name = CUSTOMER[lang]
        po = rfq.copy({"partner_id": us.id, "partner_ref": False})
        po.date_order = datetime.datetime(2026, 12, 1, 3, 0)
        po.order_line.write({"date_planned": datetime.datetime(2026, 12, 10, 3, 0)})
        po.button_confirm()
        render("purchase.report_purchaseorder", po, f"o3_customer_po_{lang}.pdf")
    finally:
        env.cr.execute("ROLLBACK TO SAVEPOINT odoo_reports")
        env.invalidate_all()
env.cr.rollback()
