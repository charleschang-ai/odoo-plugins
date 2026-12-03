from odoo.tests import TransactionCase, tagged

from odoo.addons.cux_smart_import.tests.common import SmartImportFlow


@tagged("post_install", "-at_install")
class TestPurchaseSamples(SmartImportFlow, TransactionCase):
    """Vendors' quotations become draft purchase orders (tests/samples)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ensure_sample_data()
        cls.vendor = cls.sample_partners["华东五金有限公司"]

    def order_of(self, run, ref, lines):
        result = run["result"]
        self.assertEqual(result["errors"], [])
        order = self.env["purchase.order"].browse(result["order_id"])
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.partner_id, self.vendor)
        self.assertEqual(order.partner_ref, ref)
        self.assertEqual(len(order.order_line), lines)
        return order

    def line_of(self, order, code):
        line = order.order_line.filtered(lambda l: l.product_id.default_code == code)
        self.assertEqual(len(line), 1, code)
        return line

    def tax_warning(self, run):
        return [w for w in run["result"]["warnings"] if "include taxes" in w]

    def test_u01_excel_quotation(self):
        run = self.run_file("purchase.order", "u01_vendor_quote.xlsx")
        self.assertIsNot(self.mapped(run, "交期"), "date_planned", "“7天” is a lead time, not a date")
        order = self.order_of(run, "HD-QT-0098", 3)
        cable = self.line_of(order, "EL-CB-25")
        self.assertEqual((cable.product_qty, cable.price_unit), (300, 1.9))
        self.assertEqual(run["result"]["file_total"], 1720.0)
        self.assertTrue(self.tax_warning(run), "含税单价: the taxes must be checked")
        self.assertIn("有效期30天", run["document"]["note"])

    def test_u02_pdf_quotation(self):
        run = self.run_file("purchase.order", "u02_vendor_quote.pdf")
        order = self.order_of(run, "HD-QT-0099", 3)
        self.assertEqual(self.line_of(order, "FAS-N-M8").product_qty, 5000)
        self.assertFalse(self.tax_warning(run))

    def test_u03_word_quotation(self):
        run = self.run_file("purchase.order", "u03_vendor_quote.docx")
        order = self.order_of(run, "HD-QT-0100", 3)
        self.assertEqual(self.line_of(order, "FAS-M8-30").price_unit, 0.18)
        self.assertNotIn("delivery", run["document"]["values"], "“收到订单后10天” is not a date")
        self.assertIn("收到订单后10天", run["document"]["note"])

    def test_o2_quotation_of_a_vendor_using_odoo(self):
        """The quotation a vendor prints from Odoo, in English and in Chinese,
        read by a user in either language: its number is the vendor
        reference, its expiration the deadline to order; its taxes are named
        by the vendor and are not ours."""
        vendors = {"en_US": "Acme Industrial Supply Co., Ltd.", "zh_CN": "华东五金有限公司"}
        for system in self.system_languages():
            for printed, vendor in vendors.items():
                with self.subTest(system=system, printed=printed):
                    self.use_language(system)
                    run = self.run_file("purchase.order", f"o2_vendor_quotation_{printed}.pdf")
                    found = self.key_fields(run)
                    self.assertEqual(run["document"]["partner"]["partner_id"], self.sample_partners[vendor].id)
                    self.assertTrue(found["ref"]["value"].startswith("XQ0"), "Quotation # XQ01371")
                    self.assertEqual(found["deadline"]["value"], "2026-12-20", "Expiration / 到期")
                    self.assertTrue(found["payment"]["value"])
                    note = run["document"]["note"]
                    self.assertTrue("Quotation Date" in note or "报价单日期" in note)
                    self.assertEqual(run["result"]["errors"], [])
                    order = self.env["purchase.order"].browse(run["result"]["order_id"])
                    self.assertEqual(order.partner_id, self.sample_partners[vendor])
                    self.assertEqual(order.partner_ref, found["ref"]["value"])
                    self.assertEqual(self.local_day(order, "date_order"), "2026-12-20")
                    self.assertEqual(len(order.order_line), 3)
                    line = self.line_of(order, "TL-HD-01")
                    self.assertEqual((line.product_qty, line.price_unit), (5, 268.0))
                    self.assertEqual(run["result"]["file_total"], 2370.0)

    def test_o4_dates_of_the_lines_in_both_languages(self):
        """"12/10/2026" in a file in English is the 10th of December for a
        user in Chinese too: the dates are read in the order of the file."""
        vendors = {"en_US": "Acme Industrial Supply Co., Ltd.", "zh_CN": "华东五金有限公司"}
        for system in self.system_languages():
            for printed, vendor in vendors.items():
                with self.subTest(system=system, printed=printed):
                    self.use_language(system)
                    run = self.run_file("purchase.order", f"o4_rfq_{printed}.pdf")
                    self.assertEqual(run["document"]["partner"]["partner_id"], self.sample_partners[vendor].id)
                    self.assertFalse(self.key_fields(run)["ref"]["value"], "our own number is not the vendor reference")
                    order = self.env["purchase.order"].browse(run["result"]["order_id"])
                    self.assertEqual(len(order.order_line), 3)
                    self.assertEqual(
                        {self.local_day(line, "date_planned") for line in order.order_line}, {"2026-12-10"})

    def test_u04_tax_included_and_discount(self):
        run = self.run_file("purchase.order", "u04_tax_included.xlsx")
        self.assertEqual(run["document"]["partner"]["match"], "title", "the vendor is named in the title only")
        order = self.order_of(run, "HD-QT-0101", 2)
        self.assertEqual(self.line_of(order, "TL-HD-01").discount, 5)
        self.assertEqual(run["result"]["file_total"], 570.65, "价税合计 is the total")
        self.assertTrue(self.tax_warning(run))
        self.assertEqual(self.local_day(order, "date_planned"), "2026-12-20")
