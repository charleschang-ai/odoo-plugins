from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPasteEngineRecords(TransactionCase):
    """Pasting into a list view creates records (here: contacts)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.engine = cls.env["cux.paste.engine"]
        cls.candidates = [
            {"name": "name", "label": "Name", "visible": True},
            {"name": "email", "label": "Email", "visible": True},
            {"name": "phone", "label": "Phone", "visible": True},
            {"name": "ref", "label": "Reference", "visible": False},
            # computed and readonly: never a target of a pasted column
            {"name": "is_company", "label": "Is a Company", "visible": False},
        ]
        cls.spec = {"name": {}, "email": {}, "phone": {}, "ref": {}}

    def test_header_in_chinese(self):
        rows = [["客户名称", "邮箱", "电话"], ["Acme", "acme@example.com", "123"]]
        result = self.engine.analyze("res.partner", rows, self.candidates)
        self.assertTrue(result["has_header"])
        self.assertEqual(result["mapping"], ["name", "email", "phone"])
        self.assertEqual(result["source"], ["header"] * 3)

    def test_no_header(self):
        rows = [["Acme", "acme@example.com"], ["Beta", "beta@example.com"]]
        result = self.engine.analyze("res.partner", rows, self.candidates)
        self.assertFalse(result["has_header"])
        self.assertEqual(result["mapping"][0], "name", "the first text column names the record")

    def test_create_records_and_errors(self):
        rows = [
            {"name": "Paste Partner A", "email": "a@example.com", "ref": "PA-1"},
            {"email": "no-name@example.com"},
            {"name": "Paste Partner B"},
        ]
        result = self.engine.create_records("res.partner", self.spec, rows)
        self.assertEqual(len(result["ids"]), 2)
        self.assertEqual([error["index"] for error in result["errors"]], [1],
                         "the contact without name is refused, the others are created")
        partners = self.env["res.partner"].browse(result["ids"])
        self.assertEqual(partners.mapped("name"), ["Paste Partner A", "Paste Partner B"])
        self.assertEqual(partners[0].ref, "PA-1")
        self.assertEqual(partners[0].email, "a@example.com")

    def test_list_models_setting(self):
        settings = self.env["res.config.settings"]
        self.assertIn("product.template", settings._cux_paste_list_models(), "default models")
        config = settings.create({})
        config.cux_paste_list_model_ids = self.env["ir.model"]._get("res.partner")
        config.execute()
        self.assertEqual(settings._cux_paste_list_models(), ["res.partner"])
        self.assertEqual(settings.create({}).cux_paste_list_model_ids.model, "res.partner")

    def test_text_kept_as_typed(self):
        rows = [["文件柜（三门）", "ＡＢ１"]]
        result = self.engine.resolve("res.partner", rows, ["name", "ref"])
        cells = result["rows"][0]["cells"]
        self.assertEqual(cells["0"]["value"], "文件柜（三门）", "full-width brackets are kept")
        self.assertEqual(cells["1"]["value"], "ＡＢ１")

    def test_records_in_the_domain_of_the_field(self):
        """As a field of brands only takes brands ([("type", "=", "brand")]):
        only the records of its domain match a pasted name, and the record
        created for a name is in the domain."""
        Partner = self.env["res.partner"]
        self.patch(Partner._fields["parent_id"], "domain", [("ref", "=", "PASTE-BRAND")])
        other = Partner.create({"name": "Paste Twin Name", "ref": "PASTE-MAKER"})
        rows = [["Paste Twin Name"]]
        before = self.engine.resolve("res.partner", rows, ["parent_id"])
        self.assertEqual(before["rows"][0]["cells"]["0"]["status"], "error",
                         "a record of the same name out of the domain does not match")
        result = self.engine.create_missing("res.partner", "parent_id", ["Paste Twin Name"])
        self.assertFalse(result["errors"])
        created = Partner.browse(result["created"]["Paste Twin Name"][0])
        self.assertNotEqual(created, other)
        self.assertEqual(created.ref, "PASTE-BRAND", "created with the value of the domain")
        after = self.engine.resolve("res.partner", rows, ["parent_id"])
        self.assertEqual(after["rows"][0]["cells"]["0"]["value"], created.id)
        again = self.engine.create_missing("res.partner", "parent_id", ["Paste Twin Name"])
        self.assertEqual(again["new"], [], "found the second time, not created twice")

    def test_english_not_active(self):
        """A database set up in Chinese only: English is the language of the
        context (always allowed) but not an active language, the numbers are
        read with the separators of an active one."""
        self.env["res.lang"]._activate_lang("zh_CN")
        Lang = self.env.registry["res.lang"]
        get_data, get_installed = Lang._get_data, Lang.get_installed

        def inactive_english_data(lang, **kwargs):
            # the empty data of an inactive language
            return get_data(lang, code="xx_XX") if kwargs.get("code") == "en_US" else get_data(lang, **kwargs)

        self.patch(Lang, "_get_data", inactive_english_data)
        self.patch(Lang, "get_installed", lambda lang: [l for l in get_installed(lang) if l[0] != "en_US"])
        rows = [["Name", "Phone"], ["Paste Lang Co", "1234.5"]]
        result = self.engine.with_context(lang="en_US").analyze("res.partner", rows, self.candidates)
        self.assertEqual(result["mapping"], ["name", "phone"])
        self.assertTrue(self.engine.with_context(lang="en_US")._cux_lang().decimal_point)

    def test_custom_field(self):
        self.env["ir.model.fields"].create({
            "name": "x_cux_paste_level",
            "field_description": "客户等级",
            "model_id": self.env["ir.model"]._get_id("res.partner"),
            "ttype": "char",
        })
        rows = [["名称", "客户等级"], ["Acme", "A"]]
        result = self.engine.analyze("res.partner", rows, self.candidates)
        self.assertEqual(result["mapping"], ["name", "x_cux_paste_level"])
        level = next(f for f in result["fields"] if f["name"] == "x_cux_paste_level")
        self.assertTrue(level["custom"])
        self.assertEqual(level["group"], "other")
        created = self.engine.create_records(
            "res.partner", self.spec, [{"name": "Paste Custom", "x_cux_paste_level": "A"}],
        )
        partner = self.env["res.partner"].browse(created["ids"])
        self.assertEqual(partner.x_cux_paste_level, "A", "a field out of the list is saved")

    def test_readonly_fields_are_not_candidates(self):
        rows = [["Name", "Is a Company"], ["Acme", "yes"]]
        result = self.engine.analyze("res.partner", rows, self.candidates)
        self.assertEqual(result["mapping"], ["name", False])

    def test_remembered_layout(self):
        rows = [["Mail", "Who"], ["a@example.com", "Acme"]]
        self.engine.remember(
            "res.partner", "list", False, True, rows[0], ["t", "t"], ["email", "name"],
        )
        result = self.engine.analyze("res.partner", rows, self.candidates, context_key="list",
                                     force_header=True)
        self.assertEqual(result["mapping"], ["email", "name"])
        self.assertEqual(result["source"], ["memory", "memory"])


@tagged("post_install", "-at_install")
class TestPasteEngineLines(TransactionCase):
    """Pasting into the lines of a sales order."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "sale.order.line" not in cls.env:
            cls.skipTest(cls, "the sale module is not installed")
        cls.engine = cls.env["cux.paste.engine"]
        cls.partner = cls.env["res.partner"].create({"name": "Paste Customer"})
        cls.other_partner = cls.env["res.partner"].create({"name": "Other Paste Customer"})
        cls.desk = cls.env["product.product"].create({
            "name": "Paste Desk", "default_code": "PDESK", "list_price": 100.0,
        })
        cls.chair = cls.env["product.product"].create({
            "name": "Paste Chair", "default_code": "PCHAIR", "list_price": 30.0,
        })
        cls.candidates = [
            {"name": "product_template_id", "label": "Product", "visible": False},
            {"name": "product_id", "label": "Product Variant", "visible": False},
            {"name": "name", "label": "Description", "visible": True},
            {"name": "product_uom_qty", "label": "Quantity", "visible": True},
            {"name": "price_unit", "label": "Unit Price", "visible": True},
            {"name": "discount", "label": "Disc.%", "visible": True},
            # a second quantity field must not receive another number column
            {"name": "qty_delivered", "label": "Delivered", "visible": True},
            # "单位" (unit) must not go to "单位成本" (unit cost)
            {"name": "technical_price_unit", "label": "单位成本", "visible": False},
        ]
        cls.spec = {
            fname: ({"fields": {"display_name": {}}} if fname in ("product_id", "product_template_id",
                                                               "product_uom_id") else {})
            for fname in ("product_id", "product_template_id", "name", "product_uom_qty",
                          "product_uom_id", "price_unit", "technical_price_unit", "discount",
                          "price_subtotal")
        }

    def parent(self, order=None):
        values = {"partner_id": self.partner.id}
        if order:
            values["id"] = order.id
        return {"relation_field": "order_id", "values": values}

    def test_header_with_chinese_titles(self):
        rows = [
            ["品名", "数量", "单价", "金额"],
            ["PDESK", "2", "100", "200"],
        ]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line", partner_id=self.partner.id)
        self.assertTrue(result["has_header"])
        self.assertEqual(
            result["mapping"], ["product_id", "product_uom_qty", "price_unit", False],
            "the variant is preferred to the template; the amount is not the unit price",
        )

    def test_customer_order_layout(self):
        """A customer's own order form: extra columns stay ignored."""
        rows = [
            ["序号", "客户料号", "物料名称", "规格", "订购数量", "单位", "含税单价", "金额"],
            ["1", "C-8801", "Paste Desk", "oak, 120 cm", "2", "个", "95", "190"],
            ["2", "C-8802", "Paste Chair", "grey", "4", "个", "28", "112"],
        ]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line", exclude=["order_id"])
        self.assertTrue(result["has_header"])
        self.assertEqual(
            result["mapping"],
            [False, False, "product_id", "name", "product_uom_qty", "product_uom_id", "price_unit",
             False],
            "the row number and the customer part number are ignored; the unit is the unit of "
            "measure (a field the list does not show), not the unit cost",
        )

    def test_every_field_is_proposed(self):
        rows = [["品名", "数量"], ["PDESK", "2"]]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     exclude=["order_id"])
        fields = {field["name"]: field for field in result["fields"]}
        self.assertEqual(fields["product_uom_qty"]["group"], "list")
        self.assertEqual(fields["product_id"]["group"], "hidden")
        self.assertEqual(fields["product_uom_id"]["group"], "other", "not a column of the list")
        self.assertNotIn("order_id", fields, "the document of the line is excluded")
        self.assertNotIn("price_subtotal", fields, "computed fields can't be pasted")
        self.assertNotIn("create_date", fields)
        self.assertEqual(result["suggestions"][0][0], "product_id")
        self.assertEqual(result["suggestions"][1][0], "product_uom_qty")

    def test_field_outside_the_list(self):
        """A column mapped to a field the list does not show is kept on the line."""
        self.assertNotIn("customer_lead", self.spec)
        result = self.engine.build_lines("sale.order.line", self.parent(), self.spec, [
            {"product_id": self.desk.id, "product_uom_qty": 2, "customer_lead": 7},
        ])
        values = result["lines"][0]["values"]
        self.assertEqual(values["customer_lead"], 7)
        self.assertEqual(values["price_unit"], 100.0)

    def test_search_helpers_are_not_proposed(self):
        result = self.engine.analyze("account.move.line", [["科目"], ["x"]], [], force_header=True)
        names = {field["name"] for field in result["fields"]}
        self.assertIn("account_id", names)
        self.assertNotIn("search_account_id", names, "holds no value: it only searches")
        self.assertNotIn("move_name", names, "readonly")

    def test_picture_column(self):
        """Pictures placed in cells (WPS) are copied as a formula: not a text."""
        picture = '=DISPIMG("ID_3922FF5BD85846B2AEA3BF84E38F3890",1)'
        rows = [["PDESK", "2", picture], ["PCHAIR", "4", ""]]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     exclude=["order_id"])
        self.assertEqual(result["kinds"][2], "p")
        self.assertEqual(result["mapping"], ["product_id", "product_uom_qty", False],
                         "not guessed as the description")
        self.assertEqual(result["source"][2], "picture")
        with_header = self.engine.analyze(
            "sale.order.line", [["品名", "数量", "描述"]] + rows, self.candidates,
            exclude=["order_id"],
        )
        self.assertEqual(with_header["mapping"][2], False, "whatever its title")
        forced = self.engine.resolve("sale.order.line", rows, ["product_id", "product_uom_qty", "name"])
        self.assertEqual(forced["rows"][0]["status"], "error", "the formula is never pasted as text")
        self.assertEqual(forced["rows"][1]["status"], "ok")

    def test_total_row_in_ignored_columns(self):
        """ "合计" and its amount usually sit in columns that are not mapped."""
        rows = [["1", "PDESK", "2", "200"], ["合计", "", "", "200"], ["", "", "", ""]]
        result = self.engine.resolve("sale.order.line", rows,
                                     [False, "product_id", "product_uom_qty", False])
        self.assertEqual([row["status"] for row in result["rows"]], ["ok", "total", "empty"])
        self.assertEqual(result["numbers"][1][3], 200.0, "the pasted total, to check the sum")

    def test_learned_column_title(self):
        """A title corrected once is understood in any later layout."""
        rows = [["品名", "客户料号", "数量"], ["PDESK", "C-1", "2"]]
        first = self.engine.analyze("sale.order.line", rows, self.candidates,
                                    partner_id=self.partner.id, exclude=["order_id"])
        self.assertNotEqual(first["mapping"][1], "customer_lead")
        self.engine.remember(
            "sale.order.line", "sale.order.order_line", self.partner.id, True, rows[0],
            ["t", "t", "n"], ["product_id", "customer_lead", "product_uom_qty"],
            sources=["header", "user", "header"],
        )
        other = [["客户料号", "物料", "单价"], ["C-2", "PCHAIR", "9"]]
        again = self.engine.analyze("sale.order.line", other, self.candidates,
                                    partner_id=self.other_partner.id, exclude=["order_id"])
        self.assertEqual(again["mapping"], ["customer_lead", "product_id", "price_unit"])
        self.assertEqual(again["source"][0], "learned")
        # a column the user chose to ignore stays ignored
        self.engine.remember(
            "sale.order.line", "sale.order.order_line", False, True, ["物料", "单价"],
            ["t", "n"], ["product_id", False], sources=["header", "user"],
        )
        ignored = self.engine.analyze("sale.order.line", [["物料", "单价"], ["PDESK", "9"]],
                                      self.candidates, exclude=["order_id"])
        self.assertEqual(ignored["mapping"], ["product_id", False])

    def test_create_missing_records(self):
        mapping = ["product_id"]
        rows = [["Paste Brand New Item"], ["PDESK"]]
        before = self.engine.resolve("sale.order.line", rows, mapping)
        self.assertEqual(before["rows"][0]["status"], "error")
        self.assertEqual(before["creatable"], {"product_id": "quick"})
        result = self.engine.create_missing("sale.order.line", "product_id",
                                            ["Paste Brand New Item", "PDESK", "Paste  Brand New Item "])
        self.assertFalse(result["errors"])
        self.assertEqual(result["created"]["PDESK"][0], self.desk.id, "existing records are kept")
        product = self.env["product.product"].browse(result["created"]["Paste Brand New Item"][0])
        self.assertEqual(product.name, "Paste Brand New Item")
        self.assertEqual(result["created"]["Paste  Brand New Item "][0], product.id,
                         "the same name written with other spaces is created once")
        self.assertEqual(result["new"], [product.id], "only the records created now are new")
        after = self.engine.resolve("sale.order.line", rows, mapping)
        self.assertEqual([row["status"] for row in after["rows"]], ["ok", "ok"])

    def test_names_written_differently(self):
        lamp = self.env["product.product"].create({"name": "粘贴台灯 LED"})
        rows = [["粘贴台灯LED"], ["LED 粘贴台灯"], ["paste   desk"]]
        result = self.engine.resolve("sale.order.line", rows, ["product_id"])
        cells = [row["cells"]["0"] for row in result["rows"]]
        self.assertEqual((cells[0]["value"], cells[0]["match"]), (lamp.id, "exact"),
                         "same name apart from the space")
        self.assertEqual((cells[1]["value"], cells[1]["match"]), (lamp.id, "fuzzy"),
                         "same words in another order: proposed, to be checked")
        self.assertEqual(cells[2]["value"], self.desk.id)

    def test_vendor_product_code(self):
        self.env["product.supplierinfo"].create({
            "partner_id": self.partner.id,
            "product_tmpl_id": self.desk.product_tmpl_id.id,
            "product_code": "V-778",
            "product_name": "Vendor Table",
        })
        rows = [["V-778"], ["vendor table"]]
        with_partner = self.engine.resolve("sale.order.line", rows, ["product_id"],
                                           partner_id=self.partner.id)
        self.assertEqual([row["cells"]["0"]["value"] for row in with_partner["rows"]],
                         [self.desk.id, self.desk.id])
        without = self.engine.resolve("sale.order.line", rows, ["product_id"],
                                      partner_id=self.other_partner.id)
        self.assertEqual(without["rows"][0]["status"], "error", "the codes of this vendor only")

    def test_accounting_lines(self):
        """Journal items: debit, credit, account by code, no product needed."""
        company = self.env.company
        account = self.env["account.account"].search(
            [("company_ids", "in", company.id), ("code", "!=", False)], limit=1)
        if not account:
            self.skipTest("no chart of accounts")
        rows = [
            ["科目", "摘要", "借方", "贷方", "往来单位"],
            [account.code, "办公用品", "1,200.00", "", self.partner.name],
            [f"{account.code} {account.name}", "付款", "", "(1,200.00)", ""],
        ]
        candidates = [
            {"name": fname, "label": label, "visible": True}
            for fname, label in (("account_id", "Account"), ("partner_id", "Partner"),
                                 ("name", "Label"), ("debit", "Debit"), ("credit", "Credit"))
        ]
        result = self.engine.analyze("account.move.line", rows, candidates, exclude=["move_id"])
        self.assertEqual(result["mapping"], ["account_id", "name", "debit", "credit", "partner_id"])
        resolved = self.engine.resolve("account.move.line", rows[1:], result["mapping"])
        self.assertEqual([row["status"] for row in resolved["rows"]], ["ok", "ok"])
        self.assertEqual(resolved["rows"][0]["cells"]["0"]["value"], account.id)
        self.assertEqual(resolved["rows"][1]["cells"]["0"]["value"], account.id, "code then name")
        self.assertEqual(resolved["rows"][1]["cells"]["3"]["value"], -1200.0)
        self.assertEqual(resolved["creatable"]["account_id"], "form",
                         "an account is never created from a pasted name")
        self.assertEqual(resolved["numbers"][0][2], 1200.0)
        # a line of an invoice may have no product
        lines = self.engine.resolve("account.move.line", [["", "Consulting", "500"]],
                                    ["product_id", "name", "price_unit"])
        self.assertEqual(lines["rows"][0]["status"], "ok")

    def test_taxes_by_rate_and_kind(self):
        Tax = self.env["account.tax"]
        sale_tax = Tax.create({"name": "Paste Out 7.25", "amount": 7.25, "type_tax_use": "sale"})
        Tax.create({"name": "Paste In 7.25", "amount": 7.25, "type_tax_use": "purchase"})
        rows = [["7.25%"], ["0.0725"], ["Paste In 7.25"]]
        result = self.engine.resolve("sale.order.line", rows, ["tax_ids"])
        cells = [row["cells"]["0"] for row in result["rows"]]
        self.assertEqual(cells[0]["value"], [[6, 0, [sale_tax.id]]], "the sales tax at this rate")
        self.assertEqual(cells[1]["value"], [[6, 0, [sale_tax.id]]])
        self.assertEqual(result["rows"][2]["status"], "error",
                         "a purchase tax is not found on a sales order line")

    def test_header_must_fit_content(self):
        """A header close to a label is not enough: dates don't go into a number."""
        rows = [["品名", "交货日期", "交货天数"], ["PDESK", "2026/12/15", "7"]]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     exclude=["order_id"])
        self.assertEqual(result["mapping"], ["product_id", False, "customer_lead"],
                         "the delivery date is not the lead time (交货期), the number of days is")

    def test_headers_in_several_languages(self):
        """Documents of customers in Taiwan, Hong Kong, Japan, Europe."""
        cases = [
            # Traditional Chinese
            (["品名", "訂購數量", "單價", "金額", "備註"],
             ["product_id", "product_uom_qty", "price_unit", False, "name"]),
            # Japanese
            (["品番", "数量", "単価", "金額", "備考"],
             ["product_id", "product_uom_qty", "price_unit", False, "name"]),
            # English, with the usual abbreviations
            (["Item No.", "Description", "Q'ty", "U/M", "Unit Price", "Ext. Price"],
             ["product_id", "name", "product_uom_qty", "product_uom_id", "price_unit", False]),
            # German and French
            (["Artikelnummer", "Bezeichnung", "Menge", "Einzelpreis", "Betrag"],
             ["product_id", "name", "product_uom_qty", "price_unit", False]),
            (["Référence", "Désignation", "Quantité", "Prix unitaire", "Montant"],
             ["product_id", "name", "product_uom_qty", "price_unit", False]),
        ]
        for header, expected in cases:
            rows = [header, ["PDESK", "Oak desk", "2", "Units", "95", "190"][:len(header)]]
            if len(header) == 5 and header[0] in ("品名", "品番"):
                rows[1] = ["PDESK", "2", "95", "190", "oak"]
            if header[0] == "Artikelnummer" or header[0] == "Référence":
                rows[1] = ["PDESK", "Oak desk", "2", "95", "190"]
            result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                         exclude=["order_id"])
            self.assertEqual(result["mapping"], expected, header)

    def test_labels_of_languages_not_installed(self):
        """The label of a field in a language that is not installed, read from
        the translations shipped with the module."""
        for title in ("リードタイム", "Vorlaufzeit", "前置時間"):
            rows = [["品名", title], ["PDESK", "7"]]
            result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                         exclude=["order_id"])
            self.assertEqual(result["mapping"], ["product_id", "customer_lead"], title)

    def test_names_in_another_script(self):
        cabinet = self.env["product.product"].create({"name": "粘贴办公桌"})
        result = self.engine.resolve("sale.order.line", [["粘貼辦公桌"], ["個"]],
                                     ["product_id"])
        self.assertEqual(result["rows"][0]["cells"]["0"]["value"], cabinet.id,
                         "a Traditional name finds the Simplified record")
        units = self.engine.resolve("sale.order.line", [["個"], ["張"]], ["product_uom_id"])
        self.assertEqual([row["cells"]["0"]["value"] for row in units["rows"]],
                         [self.env.ref("uom.product_uom_unit").id] * 2)

    def test_header_variants(self):
        """English labels, brackets, near spellings and row numbers."""
        rows = [
            ["No.", "Product Variant", "订货数", "单价(元)", "Disc.%", "Unit of Measure"],
            ["1", "PDESK", "2", "95", "10", "kg"],
        ]
        result = self.engine.with_context(lang="en_US").analyze(
            "sale.order.line", rows, self.candidates, exclude=["order_id"],
        )
        self.assertEqual(
            result["mapping"],
            [False, "product_id", "product_uom_qty", "price_unit", "discount", "product_uom_id"],
        )

    def test_unit_words(self):
        result = self.engine.resolve("sale.order.line", [["个"], ["PCS"], ["公斤"]], ["product_uom_id"])
        values = [row["cells"]["0"]["value"] for row in result["rows"]]
        self.assertEqual(values, [
            self.env.ref("uom.product_uom_unit").id,
            self.env.ref("uom.product_uom_unit").id,
            self.env.ref("uom.product_uom_kgm").id,
        ])

    def test_columns_guessed_from_content(self):
        rows = [
            ["Paste Desk", "Oak desk with drawers", "2", "95.50", "191"],
            ["PCHAIR", "Grey chair", "4", "28", "112"],
        ]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line")
        self.assertFalse(result["has_header"])
        self.assertEqual(
            result["mapping"], ["product_id", "name", "product_uom_qty", "price_unit", False]
        )

    def test_product_shown_under_its_list_name(self):
        """The list calls the product "Product" (its template, which cannot be
        written): the variant field that takes it is shown under that name."""
        result = self.engine.analyze("sale.order.line", [["PDESK", "2"]], self.candidates,
                                     context_key="sale.order.order_line")
        labels = {field["name"]: field["label"] for field in result["fields"]}
        self.assertEqual(labels["product_id"], "Product")
        self.assertNotIn("product_template_id", labels)
        header = self.engine.analyze("sale.order.line", [["Product Variant", "Qty"], ["PDESK", "2"]],
                                     self.candidates, force_header=True)
        self.assertEqual(header["mapping"], ["product_id", "product_uom_qty"],
                         "its own name is still recognized")

    def test_words_of_a_description_in_several_products(self):
        """A word of the description column is in the names of several
        products ("black"): the column is not taken for the products."""
        self.env["product.product"].create([
            {"name": "Paste Drawer Ambiblack"}, {"name": "Paste Chair Ambiblack"},
        ])
        rows = [
            ["Paste Brand New Desk", "2", "with assembly"],
            ["Paste Brand New Chair", "6", "Ambiblack"],
        ]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line")
        self.assertEqual(result["mapping"][0], "product_id")
        self.assertEqual(result["mapping"][2], "name")
        # short names, each found in several products: still the products
        self.env["product.product"].create([
            {"name": "Paste Lamp Red"}, {"name": "Paste Lamp Blue"},
            {"name": "Paste Shelf Red"}, {"name": "Paste Shelf Blue"},
        ])
        rows = [["Paste Lamp", "2"], ["Paste Shelf", "6"]]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line")
        self.assertEqual(result["mapping"][0], "product_id")

    def test_new_products_without_header(self):
        """Products that do not exist yet are still the product column: they
        are created (or their rows skipped) from the dialog."""
        rows = [
            ["Paste Brand New Desk", "2", "1,250.00", "", "with assembly"],
            ["Paste Brand New Chair", "6", "", "5%", "black"],
            ["Paste Brand New Lamp", "10", "85.00", "10%", ""],
        ]
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line")
        self.assertFalse(result["has_header"])
        self.assertEqual(result["mapping"][0], "product_id")
        self.assertEqual(result["mapping"][4], "name")
        single = self.engine.analyze("sale.order.line", [["Office supplies", "1", "100"]],
                                     self.candidates, context_key="sale.order.order_line")
        self.assertEqual(single["mapping"][0], "name", "a single text describes the line")

    def test_layout_keeps_guessing_columns_without_field(self):
        rows = [["Paste Brand New Desk", "2", "with assembly"],
                ["Paste Brand New Chair", "6", "black"]]
        # added while the first column had no field: it is guessed again
        self.engine.remember("sale.order.line", "sale.order.order_line", self.partner.id, False,
                             [], ["t", "n", "t"], [False, "product_uom_qty", "name"],
                             sources=[False, "content", "content"])
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line", partner_id=self.partner.id)
        self.assertTrue(result["layout"])
        self.assertEqual(result["mapping"], ["product_id", "product_uom_qty", "name"])
        # ignored by the user: it stays ignored
        self.engine.remember("sale.order.line", "sale.order.order_line", self.partner.id, False,
                             [], ["t", "n", "t"], [False, "product_uom_qty", "name"],
                             sources=["user", "content", "content"])
        result = self.engine.analyze("sale.order.line", rows, self.candidates,
                                     context_key="sale.order.order_line", partner_id=self.partner.id)
        self.assertEqual(result["mapping"], [False, "product_uom_qty", "name"])

    def test_resolve_cells(self):
        mapping = ["product_id", "product_uom_qty", "price_unit"]
        rows = [
            ["PDESK", "2", "1,200.50"],
            ["[PCHAIR] Paste Chair", "x", "30"],
            ["Unknown thing", "1", "5"],
            ["合计", "", "1235.5"],
            ["", "", ""],
        ]
        result = self.engine.resolve("sale.order.line", rows, mapping, partner_id=self.partner.id)
        statuses = [row["status"] for row in result["rows"]]
        self.assertEqual(statuses, ["ok", "error", "error", "total", "empty"],
                         "an unreadable quantity is an error of its row, not silently dropped")
        first = result["rows"][0]["cells"]
        self.assertEqual(first["0"]["value"], self.desk.id)
        self.assertEqual(first["2"]["value"], 1200.5)
        self.assertEqual(result["rows"][1]["cells"]["0"]["value"], self.chair.id)
        self.assertIsNone(result["rows"][1]["cells"]["1"]["value"], "unreadable quantity")
        self.assertEqual(result["required"], ["product_id"])

    def test_match_full_width_names(self):
        cabinet = self.env["product.product"].create({"name": "文件柜（三门）"})
        rows = [["文件柜（三门）"], ["ＰＤＥＳＫ"]]
        result = self.engine.resolve("sale.order.line", rows, ["product_id"])
        self.assertEqual(result["rows"][0]["cells"]["0"]["value"], cabinet.id,
                         "found by its name as typed, full-width brackets included")
        self.assertEqual(result["rows"][0]["cells"]["0"]["match"], "exact")
        self.assertEqual(result["rows"][1]["cells"]["0"]["value"], self.desk.id,
                         "full-width code normalized")

    def test_build_lines_like_typing(self):
        rows = [
            {"product_id": self.desk.id, "product_uom_qty": 3},
            {"product_id": self.chair.id, "product_uom_qty": 2, "price_unit": 25.0,
             "name": "Chair, pasted description"},
            {"product_template_id": self.desk.product_tmpl_id.id, "product_uom_qty": 1},
        ]
        result = self.engine.build_lines("sale.order.line", self.parent(), self.spec, rows)
        lines = result["lines"]
        self.assertFalse(any(line.get("error") for line in lines))
        desk, chair, template = (line["values"] for line in lines)
        self.assertEqual(desk["product_id"]["id"], self.desk.id)
        self.assertEqual(desk["product_uom_qty"], 3)
        self.assertEqual(desk["price_unit"], 100.0, "price of the pricelist")
        self.assertEqual(chair["price_unit"], 25.0, "the pasted price is kept")
        self.assertEqual(chair["name"], "Chair, pasted description", "the pasted description is kept")
        self.assertNotEqual(chair["technical_price_unit"], chair["price_unit"],
                            "a pasted price counts as a manual price")
        self.assertEqual(template["product_id"]["id"], self.desk.id, "template turned into its variant")

        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({
                    fname: value["id"] if isinstance(value, dict) else value
                    for fname, value in line["values"].items()
                    if fname in ("product_id", "name", "product_uom_qty", "price_unit",
                                 "technical_price_unit", "discount")
                })
                for line in lines
            ],
        })
        self.assertEqual(order.order_line.mapped("price_unit"), [100.0, 25.0, 100.0])

    def test_failed_line_does_not_block_the_others(self):
        """A line that cannot be built is reported, the others are built."""
        gone = self.env["product.product"].create({"name": "Paste Gone"})
        gone_id = gone.id
        gone.unlink()
        rows = [
            {"product_id": self.desk.id, "product_uom_qty": 1},
            {"product_id": gone_id, "product_uom_qty": 1},
            {"product_id": self.chair.id, "product_uom_qty": 2},
        ]
        lines = self.engine.build_lines("sale.order.line", self.parent(), self.spec, rows)["lines"]
        self.assertFalse(lines[0].get("error"))
        self.assertTrue(lines[1].get("error"), "the reason is given for the failed row")
        self.assertNotIn("values", lines[1])
        self.assertEqual(lines[2]["values"]["product_id"]["id"], self.chair.id)

    def test_build_lines_on_saved_order(self):
        order = self.env["sale.order"].create({"partner_id": self.partner.id})
        result = self.engine.build_lines(
            "sale.order.line", self.parent(order), self.spec,
            [{"product_id": self.chair.id, "product_uom_qty": 5}],
        )
        values = result["lines"][0]["values"]
        self.assertEqual(values["price_subtotal"], 150.0)

    def test_learned_name_must_fit_the_document(self):
        """A purchase tax learned on a bill is not used on a sales order."""
        Tax = self.env["account.tax"]
        purchase_tax = Tax.create({"name": "Paste In 6.5", "amount": 6.5, "type_tax_use": "purchase"})
        self.env["cux.paste.alias"]._cux_remember("account.tax", "TAX-X", purchase_tax.id, self.partner)
        result = self.engine.resolve("sale.order.line", [["TAX-X"]], ["tax_ids"], partner_id=self.partner.id)
        self.assertEqual(result["rows"][0]["status"], "error")

    def test_short_number_is_not_a_code(self):
        self.env["product.product"].create({"name": "Paste Two", "default_code": "2"})
        result = self.engine.resolve("sale.order.line", [["2 Door Paste Cabinet"]], ["product_id"])
        self.assertNotEqual(result["rows"][0]["cells"]["0"]["match"], "exact")

    def test_whole_numbers_and_no(self):
        result = self.engine.resolve("res.partner", [["10.5"], ["3"]], ["color"])
        cells = [row["cells"]["0"] for row in result["rows"]]
        self.assertEqual(cells[0]["status"], "error", "10.5 is not rounded into a whole number")
        self.assertEqual(cells[1]["value"], 3)
        result = self.engine.resolve("product.template", [["无"], ["是"]], ["sale_ok"])
        cells = [row["cells"]["0"] for row in result["rows"]]
        self.assertIs(cells[0]["value"], False, "无 is no in a yes/no column")
        self.assertIs(cells[1]["value"], True)

    def test_memory_keys_rebuilt_and_merged(self):
        """The keys of what was learned are recomputed when texts are compared
        another way; texts that now compare the same are merged."""
        from odoo.addons.cux_excel_paste.models.paste_alias import rebuild_keys
        from odoo.addons.cux_excel_paste.models.paste_parsers import norm_alias
        Alias = self.env["cux.paste.alias"]
        first = Alias._cux_remember("product.product", "粘贴辦公椅", self.desk.id, self.partner)
        second = Alias._cux_remember("product.product", "粘贴办公椅X", self.chair.id, self.partner)
        self.env.flush_all()
        # as stored by the previous version: two keys for the same name
        self.env.cr.execute("UPDATE cux_paste_alias SET name = %s, name_norm = %s WHERE id = %s",
                            ["粘贴办公椅", "粘贴办公椅-old", second.id])
        self.env.cr.execute("UPDATE cux_paste_alias SET name_norm = %s WHERE id = %s",
                            ["粘贴辦公椅-old", first.id])
        merged = rebuild_keys(self.env.cr, "cux_paste_alias", "name", "name_norm", norm_alias)
        self.assertEqual(merged, 1)
        Alias.invalidate_model()
        left = Alias.search([("name_norm", "=", "粘贴办公椅")])
        self.assertEqual(len(left), 1)
        self.assertEqual(left.use_count, 2, "the uses are added up")

    def test_picked_record_must_be_readable(self):
        self.engine.remember(
            "sale.order.line", "sale.order.order_line", self.partner.id, False, [], ["t"], ["product_id"],
            [{"field": "product_id", "text": "Paste Ghost", "res_id": 999999999}],
        )
        self.assertFalse(self.env["cux.paste.alias"].search([("name", "=", "Paste Ghost")]))

    def test_picked_record_is_learned_per_partner(self):
        mapping = ["product_id"]
        rows = [["office desk XL"]]
        before = self.engine.resolve("sale.order.line", rows, mapping, partner_id=self.partner.id)
        self.assertEqual(before["rows"][0]["status"], "error")
        self.engine.remember(
            "sale.order.line", "sale.order.order_line", self.partner.id, False, [], ["t"], mapping,
            [{"field": "product_id", "text": "Office Desk XL ", "res_id": self.desk.id}],
        )
        after = self.engine.resolve("sale.order.line", rows, mapping, partner_id=self.partner.id)
        self.assertEqual(after["rows"][0]["status"], "ok")
        self.assertEqual(after["rows"][0]["cells"]["0"]["match"], "alias")
        other = self.engine.resolve("sale.order.line", rows, mapping, partner_id=self.other_partner.id)
        self.assertEqual(other["rows"][0]["status"], "error", "learned for this customer only")
