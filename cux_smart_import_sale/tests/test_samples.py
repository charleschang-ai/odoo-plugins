from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.cux_smart_import.tests.common import SmartImportFlow


@tagged("post_install", "-at_install")
class TestSaleSamples(SmartImportFlow, TransactionCase):
    """Customers' purchase orders become draft sales orders (tests/samples)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ensure_sample_data()

    def assertOrder(self, run, customer, ref, lines, total=None):
        result = run["result"]
        self.assertEqual(result["errors"], [])
        order = self.env["sale.order"].browse(result["order_id"])
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.partner_id, self.sample_partners[customer])
        self.assertEqual(order.client_order_ref, ref)
        self.assertEqual(len(order.order_line), lines)
        if total is not None:
            self.assertEqual(result["file_total"], total)
            self.assertFalse(
                [w for w in result["warnings"] if "total" in w.lower()],
                "the total of the file matches the order",
            )
        self.assertEqual(run["job"].created_ids, order.ids)
        self.assertTrue(order.message_ids.attachment_ids, "the file is kept in the chatter")
        self.assertLessEqual(len(order.message_ids), 3, "no change message for every line")
        return order

    def assertLine(self, order, code, qty, price):
        line = order.order_line.filtered(lambda l: l.product_id.default_code == code)
        self.assertEqual(len(line), 1, code)
        self.assertEqual(line.product_uom_qty, qty, code)
        self.assertEqual(line.price_unit, price, code)

    def test_s01_excel_purchase_order(self):
        run = self.run_file("sale.order", "s01_customer_po.xlsx")
        self.assertEqual(run["document"]["partner"]["match"], "exact")
        self.assertEqual(run["document"]["values"]["delivery"], "2026-12-05")
        self.assertIn("联系人", run["document"]["note"], "unknown labels are kept as notes")
        order = self.assertOrder(run, "上海某某贸易有限公司", "PO-SH-20261120", 4, 1930.0)
        self.assertLine(order, "FAS-W-M8", 2000, 0.06)
        self.assertEqual(self.local_day(order, "commitment_date"), "2026-12-05")

    def test_s02_word_purchase_order(self):
        run = self.run_file("sale.order", "s02_customer_po.docx")
        self.assertEqual(run["parsed"]["kind"], "word")
        self.assertEqual(run["document"]["values"]["delivery"], "2026-12-06", "2026年12月6日")
        order = self.assertOrder(run, "上海某某贸易有限公司", "PO-SH-20261121", 4, 1930.0)
        self.assertLine(order, "TL-HD-01", 5, 268.0)

    def test_s03_pdf_purchase_order_with_borders(self):
        run = self.run_file("sale.order", "s03_customer_po_cn.pdf")
        self.assertEqual(run["parsed"]["kind"], "pdf")
        order = self.assertOrder(run, "上海某某贸易有限公司", "PO-SH-20261122", 4, 1930.0)
        self.assertLine(order, "FAS-M8-30", 1000, 0.35)

    def test_s04_english_pdf_without_borders(self):
        run = self.run_file("sale.order", "s04_customer_po_en.pdf")
        order = self.assertOrder(run, "Acme Industrial Supply Co., Ltd.", "ACME-PO-7781", 3, 4270.0)
        drill = order.order_line.filtered(lambda l: l.product_id.default_code == "TL-HD-01")
        self.assertIn("two batteries", drill.name, "the description wrapped on two lines is whole")
        self.assertLine(order, "PK-BOX-L", 100, 6.8)

    def test_s05_two_pages_header_printed_twice(self):
        run = self.run_file("sale.order", "s05_customer_po_multipage.pdf")
        order = self.assertOrder(run, "上海某某贸易有限公司", "PO-SH-20261130", 60)
        self.assertEqual(sorted(order.order_line.mapped("product_uom_qty"))[-1], 600)

    def test_s06_new_customer_products_by_name(self):
        Engine = self.env["cux.smart.import.engine"]
        with self.assertRaises(UserError):
            # the customer is not known: it must be chosen first
            self.run_file("sale.order", "s06_unknown_customer.xlsx")
        customer = self.env["res.partner"].create({"name": "深圳新客户科技有限公司", "is_company": True})
        run = self.run_file("sale.order", "s06_unknown_customer.xlsx", partner_id=customer.id)
        self.assertEqual(self.mapped(run, "品名"), "product_id", "the names are the products")
        order = self.env["sale.order"].browse(run["result"]["order_id"])
        self.assertEqual(order.partner_id, customer)
        self.assertLine(order, "TL-SD-06", 2, 45.5)
        # now known by name
        found = Engine._cux_find_partner("深圳新客户科技有限公司")
        self.assertEqual(found["partner_id"], customer.id)

    def test_contract_labels_with_brackets(self):
        pairs, _free = self.env["cux.smart.import.engine"]._cux_label_pairs([
            ["甲方（需方）：上海某某贸易有限公司"],
            ["合同编号：HT-1　　Delivery Date (ETA): 2026-12-01"],
        ])
        self.assertEqual(
            [(role, value) for role, _label, value in pairs],
            [("customer", "上海某某贸易有限公司"), ("ref", "HT-1"), ("delivery", "2026-12-01")],
        )

    def test_custom_fields_need_no_setup(self):
        """Fields added to the order and to its lines (Studio, other modules)
        are filled when the file names them by their label."""
        import io  # noqa: PLC0415

        import openpyxl  # noqa: PLC0415

        Fields = self.env["ir.model.fields"]
        Fields.create({
            "name": "x_si_project", "ttype": "char", "field_description": "项目号",
            "model_id": self.env["ir.model"]._get_id("sale.order"),
        })
        Fields.create({
            "name": "x_si_batch", "ttype": "char", "field_description": "批次要求",
            "model_id": self.env["ir.model"]._get_id("sale.order.line"),
        })
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.append(["客户：上海某某贸易有限公司", "", "订单号：CF-001"])
        sheet.append(["项目号：P-2026-08", "", "联系人：王经理"])
        sheet.append(["物料编码", "数量", "单价", "批次要求", "内部流水"])
        sheet.append(["FAS-M8-30", 100, 0.35, "同一批次", "A1"])
        sheet.append(["TL-HD-01", 2, 268, "11月后生产", "A2"])
        buffer = io.BytesIO()
        book.save(buffer)

        target = self.env["cux.smart.import.engine"].get_target("sale.order")
        groups = {cand["name"]: cand["group"] for cand in target["candidates"]}
        self.assertEqual(groups["product_id"], "main")
        self.assertEqual(groups["x_si_batch"], "all", "any other field can be chosen")
        self.assertNotIn("order_id", groups)

        run = self.run_file("sale.order", "custom.xlsx", content=buffer.getvalue())
        self.assertEqual(self.mapped(run, "批次要求"), "x_si_batch")
        self.assertFalse(self.mapped(run, "内部流水"), "an unknown column is not guessed")
        self.assertEqual([item["name"] for item in run["document"]["extra"]], ["x_si_project"])
        self.assertIn("联系人", run["document"]["note"], "a label that is no field stays a note")
        order = self.env["sale.order"].browse(run["result"]["order_id"])
        self.assertEqual(order.client_order_ref, "CF-001")
        self.assertEqual(order.x_si_project, "P-2026-08")
        self.assertEqual(order.order_line.mapped("x_si_batch"), ["同一批次", "11月后生产"])

    def test_s08_english_column_titles(self):
        run = self.run_file("sale.order", "s08_customer_po_english.xlsx")
        self.assertEqual(
            [run["mapping"][run["header"].index(title)] for title in
             ["Line", "Part No.", "Item Description", "Q'ty", "UOM", "Unit Price (USD)", "Ext. Price"]],
            [False, "product_id", "name", "product_uom_qty", "product_uom_id", "price_unit", False],
        )
        self.assertEqual(run["document"]["values"]["delivery"], "2026-12-18", "Dec 18, 2026")
        order = self.assertOrder(run, "Acme Industrial Supply Co., Ltd.", "ACME-PO-7790", 3, 5941.0)
        self.assertLine(order, "PK-BOX-L", 200, 6.8)

    def test_s09_traditional_chinese_and_minguo_dates(self):
        run = self.run_file("sale.order", "s09_customer_po_traditional.pdf")
        self.assertEqual(
            run["document"]["partner"]["partner_id"], self.sample_partners["上海某某贸易有限公司"].id,
            "上海某某貿易有限公司 is the customer recorded in Simplified Chinese",
        )
        self.assertEqual(run["document"]["values"]["delivery"], "2026-12-15", "民國115年12月15日")
        self.assertEqual(self.mapped(run, "數量"), "product_uom_qty")
        self.assertEqual(self.mapped(run, "單價"), "price_unit")
        self.assertFalse(self.mapped(run, "金額"))
        order = self.assertOrder(run, "上海某某贸易有限公司", "TW-PO-1150088", 3, 1039.0)
        self.assertLine(order, "TL-HD-01", 3, 268.0)
        self.assertEqual(order.order_line.product_uom_id, self.env.ref("uom.product_uom_unit"), "個, 臺")

    def key_fields_file(self, salesperson):
        """A quotation request with the key fields of an order above the lines."""
        import io

        import openpyxl

        book = openpyxl.Workbook()
        sheet = book.active
        for row in [
            ["客户：", "上海某某贸易有限公司"],
            ["订单号：", "KF-2026-001"],
            ["报价日期：", "2026-11-20"],
            ["报价有效期：", "30天"],
            ["付款方式：", "月结30天"],
            ["币种：", "USD"],
            ["销售员：", salesperson],
            ["交货条款：", "FOB Shanghai"],
            [],
            ["产品编码", "产品名称", "数量", "单价"],
            ["FAS-M8-30", "六角螺栓", 1000, 0.35],
            ["TL-HD-01", "手电钻", 2, 268],
        ]:
            sheet.append(row)
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    def test_key_fields_of_the_order(self):
        """Quotation date, validity, payment terms, salesperson, currency and
        incoterm are read from the labels of the file."""
        seller = self.env["res.users"].create({
            "name": "演示销售员甲", "login": "cux_si_seller_test",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        usd = self.env.ref("base.USD")
        pricelist = self.env["product.pricelist"].create({"name": "USD prices", "currency_id": usd.id})
        run = self.run_file("sale.order", "key_fields.xlsx", content=self.key_fields_file(seller.name))
        fields_found = {item["role"]: item for item in run["document"]["fields"]}
        self.assertEqual(fields_found["date"]["value"], "2026-11-20")
        self.assertEqual(fields_found["validity"]["value"], "2026-12-20", "30 days from the quotation date")
        self.assertEqual(fields_found["user"]["value"], seller.id)
        self.assertEqual(fields_found["payment"]["text"], "月结30天")
        self.assertTrue(fields_found["payment"]["value"], "payment terms of 30 days, found or created")
        if "currency" in fields_found:
            self.assertEqual(fields_found["currency"]["value"],
                             pricelist.id if fields_found["currency"]["name"] == "pricelist_id" else usd.id)
        order = self.env["sale.order"].browse(run["result"]["order_id"])
        self.assertEqual(order.client_order_ref, "KF-2026-001")
        self.assertEqual(self.local_day(order, "date_order"), "2026-11-20")
        self.assertEqual(order.validity_date.isoformat(), "2026-12-20")
        self.assertEqual(order.user_id, seller)
        self.assertEqual(order.payment_term_id.line_ids.mapped("nb_days"), [30])
        self.assertEqual(order.currency_id, usd)
        self.assertEqual(len(order.order_line), 2)
        if "incoterm" in fields_found:
            self.assertEqual(order.incoterm.code, "FOB")
            if "incoterm_location" in order._fields:
                self.assertEqual(order.incoterm_location, "Shanghai")

    def test_o1_quotation_of_odoo_in_both_languages(self):
        """The quotation printed by Odoo, in English and in Chinese, read by a
        user in English and by a user in Chinese: the labels are above their
        values, the customer is an address without label, the quantities are
        written with their unit and two columns have no title."""
        customers = {"en_US": "Acme Industrial Supply Co., Ltd.", "zh_CN": "上海某某贸易有限公司"}
        for system in self.system_languages():
            for printed, customer in customers.items():
                with self.subTest(system=system, printed=printed):
                    self.use_language(system)
                    run = self.run_file("sale.order", f"o1_quotation_{printed}.pdf")
                    found = self.key_fields(run)
                    self.assertEqual(run["document"]["partner"]["partner_id"], self.sample_partners[customer].id)
                    self.assertEqual(found["ref"]["value"], "PO-SH-7788", "Your Reference / 您的参考")
                    self.assertEqual(found["date"]["value"], "2026-11-20", "11/20/2026 and 2026/11/20")
                    self.assertEqual(found["validity"]["value"], "2026-12-20", "Expiration / 到期")
                    self.assertTrue(found["payment"]["value"], "Payment terms: 30 Days / 付款条款：30天内付款")
                    self.assertIn("XQ0", run["document"]["note"], "our own number is kept as a note")
                    self.assertNotIn("Page", run["document"]["note"])
                    self.assertNotIn("页", run["document"]["note"])
                    order = self.assertOrder(run, customer, "PO-SH-7788", 3, 2370.0)
                    self.assertEqual(self.local_day(order, "date_order"), "2026-11-20")
                    self.assertEqual(order.validity_date.isoformat(), "2026-12-20")
                    self.assertEqual(order.payment_term_id.line_ids.mapped("nb_days"), [30])
                    self.assertLine(order, "FAS-M8-30", 1000, 0.35)
                    self.assertLine(order, "TL-HD-01", 5, 268.0)
                    self.assertEqual(order.order_line.product_uom_id, self.env.ref("uom.product_uom_unit"),
                                     "“5.00 Units” and “5.00 单位” are a quantity and its unit")

    def test_o3_purchase_order_of_a_customer_using_odoo(self):
        """The purchase order a customer prints from Odoo becomes our sales
        order: its number is the customer reference, its expected arrival
        our delivery date; its buyer and its deadline are notes."""
        customers = {"en_US": "Acme Industrial Supply Co., Ltd.", "zh_CN": "上海某某贸易有限公司"}
        for system in self.system_languages():
            for printed, customer in customers.items():
                with self.subTest(system=system, printed=printed):
                    self.use_language(system)
                    run = self.run_file("sale.order", f"o3_customer_po_{printed}.pdf")
                    found = self.key_fields(run)
                    self.assertTrue(found["ref"]["value"].startswith("PR0"), "Request for Quotation #PR00796")
                    self.assertEqual(found["delivery"]["value"], "2026-12-10", "Expected Arrival / 预计到达")
                    self.assertFalse(found["user"]["value"], "the buyer of the customer is not our salesperson")
                    self.assertFalse(found["user"]["text"])
                    note = run["document"]["note"]
                    self.assertTrue("Order Deadline" in note or "订购截止日期" in note)
                    self.assertTrue("Buyer" in note or "买家" in note)
                    order = self.assertOrder(run, customer, found["ref"]["value"], 3, 2370.0)
                    self.assertEqual(self.local_day(order, "commitment_date"), "2026-12-10")
                    body = str(order.message_ids.filtered("attachment_ids")[:1].body)
                    self.assertIn("Deadline" if printed == "en_US" else "截止", body, "the notes are in the chatter")
                    self.assertNotIn("&lt;p&gt;", body, "as HTML, not escaped")
                    self.assertLine(order, "PK-BOX-L", 100, 6.8)

    def labels_file(self, rows):
        import io

        import openpyxl

        book = openpyxl.Workbook()
        for row in rows:
            book.active.append(row)
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    def test_labels_without_colon_and_dates_day_first(self):
        """Excel files write a label in a cell and its value in the next one,
        or under it, without colon; "20/11/2026" tells that the dates of the
        file are written day first, "05/12/2026" is then the 5th of December."""
        content = self.labels_file([
            ["QUOTATION"],
            ["Customer", "Acme Industrial Supply Co., Ltd.", "", "Quotation Date", "20/11/2026"],
            ["PO Number", "ACME-7799", "", "Valid Until", "05/12/2026"],
            ["Payment Terms", "Delivery Date"],
            ["Net 30", "06/12/2026"],
            [],
            ["Item No.", "Description", "Qty", "Unit Price"],
            ["FAS-M8-30", "Hex bolt", 100, 0.35],
            ["TL-HD-01", "Drill", 2, 268],
        ])
        for system in self.system_languages():
            with self.subTest(system=system):
                self.use_language(system)
                run = self.run_file("sale.order", "labels.xlsx", content=content)
                found = self.key_fields(run)
                self.assertEqual(run["document"]["partner"]["partner_id"],
                                 self.sample_partners["Acme Industrial Supply Co., Ltd."].id)
                self.assertEqual(found["ref"]["value"], "ACME-7799")
                self.assertEqual(found["date"]["value"], "2026-11-20")
                self.assertEqual(found["validity"]["value"], "2026-12-05")
                self.assertEqual(found["delivery"]["value"], "2026-12-06")
                self.assertTrue(found["payment"]["value"], "Net 30")
                self.assertOrder(run, "Acme Industrial Supply Co., Ltd.", "ACME-7799", 2)

    def test_unknown_company_is_proposed(self):
        """A customer that does not exist yet: the company named above the
        table is proposed, to be searched or created; our own name is not."""
        content = self.labels_file([
            [self.env.company.name],
            ["Globex Trading Ltd."],
            ["12 Harbour Street, Singapore"],
            ["Purchase Order", "GX-5501"],
            [],
            ["Item No.", "Description", "Qty", "Unit Price"],
            ["FAS-M8-30", "Hex bolt", 100, 0.35],
        ])
        parsed = self.env["cux.smart.import.engine"].parse(
            "sale.order", "unknown.xlsx", __import__("base64").b64encode(content).decode())
        document = parsed["sheets"][parsed["default_sheet"]]["document"]
        self.assertFalse(document["partner"]["partner_id"])
        self.assertEqual(document["partner"]["text"], "Globex Trading Ltd.")
        found = {item["role"]: item for item in document["fields"]}
        self.assertEqual(found["ref"]["value"], "GX-5501")
        # one click in the dialog creates it
        created = self.env["cux.smart.import.engine"].create_partner("sale.order", document["partner"]["text"])
        partner = self.env["res.partner"].browse(created["id"])
        self.assertEqual(partner.name, "Globex Trading Ltd.")
        self.assertFalse(partner.parent_id)
        if "customer_rank" in partner._fields:
            self.assertEqual(partner.customer_rank, 1)

    def test_new_customer_created_with_the_order(self):
        """A customer that does not exist: the dialog proposes to create it
        with the address, phone and e-mail written under its name; it is
        created with the order, found by its name next time, and deleted
        when the import is undone."""
        content = self.labels_file([
            [self.env.company.name],
            ["Initech Components Pte. Ltd."],
            ["12 Harbour Street, #08-01"],
            ["Singapore, 049321"],
            ["Tel: +65 6123 4567", "", "Email: buyer@initech.example"],
            ["Purchase Order", "IN-7001"],
            [],
            ["Item No.", "Description", "Qty", "Unit Price"],
            ["FAS-M8-30", "Hex bolt", 100, 0.35],
        ])
        parsed = self.env["cux.smart.import.engine"].parse(
            "sale.order", "initech.xlsx", __import__("base64").b64encode(content).decode())
        partner = parsed["sheets"][parsed["default_sheet"]]["document"]["partner"]
        details = partner["details"]
        self.assertFalse(partner["partner_id"])
        self.assertEqual(partner["text"], "Initech Components Pte. Ltd.")
        self.assertEqual(details.get("street"), "12 Harbour Street, #08-01")
        self.assertEqual(details.get("zip"), "049321")
        self.assertEqual(details.get("country_id"), self.env.ref("base.sg").id)
        self.assertEqual(details.get("phone"), "+65 6123 4567")
        self.assertEqual(details.get("email"), "buyer@initech.example")

        new_partner = {"name": partner["text"], **{
            key: details[key] for key in ("street", "zip", "country_id", "phone", "email") if key in details
        }}
        run = self.run_file("sale.order", "initech.xlsx", content=content, new_partner=new_partner)
        order = self.env["sale.order"].browse(run["result"]["order_id"])
        customer = order.partner_id
        self.assertEqual(customer.name, "Initech Components Pte. Ltd.")
        self.assertEqual((customer.street, customer.zip, customer.country_id.code), ("12 Harbour Street, #08-01", "049321", "SG"))
        self.assertEqual((customer.phone, customer.email), ("+65 6123 4567", "buyer@initech.example"))
        self.assertEqual(run["result"]["partner_created"], customer.display_name)
        self.assertEqual(run["job"].created_partner_id, customer)
        self.assertEqual(order.client_order_ref, "IN-7001")

        # the next file naming it finds it
        again = self.env["cux.smart.import.engine"].parse(
            "sale.order", "initech.xlsx", __import__("base64").b64encode(content).decode())
        self.assertEqual(again["sheets"][again["default_sheet"]]["document"]["partner"]["partner_id"], customer.id)

        run["job"].action_undo()
        self.assertFalse(order.exists())
        self.assertFalse(customer.exists(), "the customer created with the order is deleted with it")

    def test_infos_of_the_file(self):
        """What the file says and goes to no field is listed apart, to be
        kept in the chatter: labels with their values, lines without label."""
        run = self.run_file("sale.order", "o3_customer_po_en_US.pdf")
        infos = {(item["label"], item["value"]) for item in run["document"]["infos"]}
        self.assertIn(("Buyer", "Administrator"), infos)
        self.assertIn(("Order Deadline", "12/01/2026"), infos)
        found = self.key_fields(run)
        self.assertEqual(found["delivery"]["source_label"], "Expected Arrival")
        self.assertTrue(self.key_fields(self.run_file("sale.order", "o1_quotation_en_US.pdf"))["currency"]["inferred"])

    def test_s07_scanned_pdf_is_refused(self):
        with self.assertRaisesRegex(UserError, "scan"):
            self.run_file("sale.order", "s07_scanned.pdf")

    def test_undo_deletes_the_draft(self):
        run = self.run_file("sale.order", "s01_customer_po.xlsx")
        order = self.env["sale.order"].browse(run["result"]["order_id"])
        self.env["cux.smart.import.engine"].undo(run["job"].id)
        self.assertFalse(order.exists())
