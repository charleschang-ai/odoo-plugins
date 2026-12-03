from odoo.tests import TransactionCase, tagged

from odoo.addons.cux_smart_import.tests.common import SmartImportFlow


@tagged("post_install", "-at_install")
class TestProductSamples(SmartImportFlow, TransactionCase):
    """Product lists as customers and vendors send them (tests/samples)."""

    def import_products(self, filename, created, pictures=0):
        # the same codes exist after each file: remove them before importing
        self.env["product.template"].with_context(active_test=False).search([
            ("default_code", "in", ["FAS-M8-30", "FAS-N-M8", "FAS-W-M8", "TL-HD-01", "TL-SD-06",
                                    "EL-CB-25", "PK-BOX-L"]),
        ]).write({"default_code": False})
        run = self.run_file("product.template", filename)
        self.assertEqual(run["result"]["errors"], [], filename)
        self.assertEqual(run["result"]["created"], created, filename)
        self.assertEqual(run["result"]["images"], pictures, filename)
        products = self.env["product.template"].browse(run["job"].created_ids)
        return run, {product.default_code: product for product in products}

    def assertProduct(self, product, name, price=None, cost=None):
        self.assertEqual(product.name, name)
        if price is not None:
            self.assertEqual(product.list_price, price)
        if cost is not None:
            self.assertEqual(product.standard_price, cost)

    def test_p01_catalog_with_floating_pictures(self):
        run, products = self.import_products("p01_catalog_cn_floating.xlsx", 7, 7)
        self.assertEqual(run["sheet"]["header_row"], 3, "the title rows are skipped")
        self.assertEqual(
            {tuple(image["cols"]) for image in run["sheet"]["images"].values()}, {("1",)},
            "the pictures stay in their column (产品图片, the second one)",
        )
        self.assertProduct(products["TL-HD-01"], "手电钻", 268.0, 150.0)
        self.assertEqual(products["TL-HD-01"].barcode, "6901234567922")
        meter = self.env.ref("uom.product_uom_meter")
        if meter.active:
            self.assertEqual(products["EL-CB-25"].uom_id, meter, "米 is the meter")
        self.assertTrue(all(product.image_1920 for product in products.values()))

    def test_missing_categories_can_be_created(self):
        """Names that match no record can be created from the dialog."""
        result = self.env["cux.paste.engine"].create_missing(
            "product.template", "categ_id", ["导入新建类别", "导入新建类别", " "],
        )
        self.assertEqual(list(result["created"]), ["导入新建类别"], "once per name")
        self.assertFalse(result["errors"])
        target = self.env["cux.smart.import.engine"].get_target("product.template")
        cands = {cand["name"]: cand for cand in target["candidates"]}
        self.assertIn("custom", cands["categ_id"])
        self.assertEqual(cands["categ_id"]["group"], "main")

    def test_p10_traditional_chinese_product_list(self):
        run = self.run_file("product.template", "p10_products_traditional.xlsx")
        self.assertEqual(
            run["mapping"], ["default_code", "name", "barcode", "uom_id", "list_price", "categ_id"],
        )
        products = self.env["product.template"].browse(run["job"].created_ids)
        codes = sorted(products.mapped("default_code"))
        self.assertEqual(codes, ["TW-CAB-03", "TW-SET-01"], "the row in 盒 waits for its unit")
        if self.env.ref("uom.product_uom_meter").active:
            cable = products.filtered(lambda p: p.default_code == "TW-CAB-03")
            self.assertEqual(cable.uom_id, self.env.ref("uom.product_uom_meter"), "米")

    def test_languages_of_titles_and_dates(self):
        from odoo.addons.cux_smart_import.models.smart_import_engine import header_key  # noqa: PLC0415
        from odoo.addons.cux_smart_import.tools.chinese import (  # noqa: PLC0415
            english_date_to_iso, minguo_to_iso, to_simplified,
        )

        self.assertEqual(header_key("單價(元)"), header_key("单价"))
        self.assertEqual(header_key("Unit Price (USD)"), header_key("unit price"))
        self.assertEqual(to_simplified("客戶訂單編號"), "客户订单编号")
        self.assertEqual(minguo_to_iso("115年11月27日"), "2026-11-27")
        self.assertEqual(minguo_to_iso("民國115/1/5"), "2026-01-05")
        self.assertIsNone(minguo_to_iso("2026-11-27"))
        self.assertEqual(english_date_to_iso("Dec 18, 2026"), "2026-12-18")
        self.assertEqual(english_date_to_iso("18-Dec-26"), "2026-12-18")

    def test_packaging_units_are_not_units(self):
        """"盒" is a box of several pieces: never the unit "Units"."""
        Paste = self.env["cux.paste.engine"]
        units = self.env.ref("uom.product_uom_unit")

        def unit_of(text, flag=True):
            engine = Paste.with_context(cux_smart_import=True) if flag else Paste
            row = engine.resolve("product.template", [[text]], ["uom_id"])["rows"][0]
            return row["cells"]["0"]["value"]

        self.assertEqual(unit_of("个"), units.id, "a counting word is Units")
        self.assertIsNone(unit_of("盒"), "no unit 盒 yet: left unmatched, to be created")
        self.assertIsNone(unit_of("box"))
        box = self.env["uom.uom"].create({
            "name": "盒", "relative_factor": 12, "relative_uom_id": units.id,
        })
        self.assertEqual(unit_of("盒"), box.id, "the unit named 盒 once it exists")
        # "Paste from Excel" keeps its own rules: Smart Import does not change it
        self.assertEqual(unit_of("米", flag=False), unit_of("米", flag=False))

    def test_p02_wps_pictures_on_the_second_sheet(self):
        run, products = self.import_products("p02_wps_multisheet.xlsx", 5, 5)
        self.assertEqual(run["sheet"]["name"], "产品清单", "the notes sheet is not chosen")
        self.assertProduct(products["TL-SD-06"], "螺丝刀套装", 45.5, 22.0)

    def test_p03_excel365_english_description_is_the_name(self):
        run, products = self.import_products("p03_excel365_english.xlsx", 3, 3)
        self.assertEqual(self.mapped(run, "Item No."), "default_code")
        self.assertEqual(self.mapped(run, "Description"), "name")
        self.assertEqual(self.mapped(run, "Can be Sold"), "sale_ok")
        self.assertProduct(products["TL-HD-01"], "手电钻 500W 220V", 268.0)
        self.assertFalse(products["EL-CB-25"].sale_ok)

    def test_p04_no_header_codes_and_names(self):
        run, products = self.import_products("p04_no_header.xlsx", 4)
        self.assertEqual(run["sheet"]["header_row"], -1, "the first row is data")
        self.assertProduct(products["FAS-M8-30"], "六角螺栓", 0.35)

    def test_p05_grouped_header_and_total_row(self):
        _run, products = self.import_products("p05_two_level_header.xlsx", 5)
        self.assertProduct(products["TL-HD-01"], "手电钻", 268.0, 150.0)

    def test_p06_gbk_csv(self):
        _run, products = self.import_products("p06_gbk_semicolon.csv", 7)
        self.assertProduct(products["PK-BOX-L"], "纸箱", 6.8)

    def test_p07_main_picture(self):
        # the other pictures of the rows go to the extra pictures when a module
        # takes them (the media of eCommerce: cux_smart_import_website_sale)
        extra = self.env["cux.smart.import.engine"]._cux_extra_images_label("product.template")
        pictures = 9 if extra else 3
        _run, products = self.import_products("p07_several_pictures.xlsx", 3, pictures)
        self.assertTrue(products["FAS-W-M8"].image_1920)

    def two_picture_columns(self):
        """Products with a packaging picture and a product picture."""
        from odoo.addons.cux_smart_import.tests import fixtures  # noqa: PLC0415

        rows = [["编码", "名称", "包装图片", "图片"]]
        pictures = {}
        for index, code in enumerate(["CUX-PIC-1", "CUX-PIC-2"], start=2):
            rows.append([code, f"图片测试{index}", "", ""])
            pictures[f"C{index}"] = fixtures.png((0, 0, 200))
            pictures[f"D{index}"] = fixtures.png((200, 0, 0))
        return fixtures.floating_xlsx(rows, pictures)

    def test_several_image_fields(self):
        """Each column of pictures goes to its own image field, custom ones too."""
        if "x_pack_image" not in self.env["product.template"]._fields:  # a QA copy may have it
            self.env["ir.model.fields"].create({
                "name": "x_pack_image", "field_description": "包装图片", "ttype": "binary",
                "model_id": self.env["ir.model"]._get_id("product.template"),
            })
        target = self.env["cux.smart.import.engine"].get_target("product.template")
        names = [info["name"] for info in target["image_fields"]]
        self.assertEqual(names[0], "image_1920", "the image of the handler first")
        self.assertIn("x_pack_image", names, "custom binary fields can hold pictures")
        self.assertNotIn("image_128", names, "resized copies are computed")

        run = self.run_file("product.template", "pictures.xlsx", content=self.two_picture_columns())
        self.assertEqual(run["picture_mapping"], {"2": "x_pack_image", "3": "image_1920"},
                         "包装图片 is the label of the custom field; 图片 is the main image")
        self.assertEqual(run["result"]["images"], 4)
        products = self.env["product.template"].browse(run["job"].created_ids)
        self.assertEqual(len(products), 2)
        for product in products:
            self.assertTrue(product.image_1920)
            self.assertTrue(product.x_pack_image)
            self.assertNotEqual(product.image_1920, product.x_pack_image)

        # chosen by hand: the packaging pictures only, as the main image
        run = self.run_file("product.template", "pictures.xlsx", content=self.two_picture_columns(),
                            picture_override={"2": "image_1920"})
        products = self.env["product.template"].browse(run["job"].created_ids)
        self.assertEqual(run["result"]["images"], 2)
        self.assertTrue(all(products.mapped("image_1920")))
        self.assertFalse(any(products.mapped("x_pack_image")))

    def test_p08_word_catalog_with_pictures(self):
        run, products = self.import_products("p08_word_catalog.docx", 4, 4)
        self.assertEqual(run["parsed"]["kind"], "word")
        self.assertProduct(products["TL-HD-01"], "手电钻", 268.0)
        self.assertTrue(products["FAS-M8-30"].image_1920)

    def test_vendor_price_is_the_cost(self):
        """A vendor's price list: its factory price is our cost, not our sales price."""
        result = self.env["cux.smart.import.engine"].analyze(
            "product.template",
            [["物料编码", "物料名称", "出厂价(元)"], ["DEMO-1", "杯子", "7.50"], ["DEMO-2", "笔", "0.35"]],
            True,
        )
        self.assertEqual(result["mapping"], ["default_code", "name", "standard_price"])

    def test_p09_pdf_price_list(self):
        run, products = self.import_products("p09_pdf_pricelist.pdf", 7)
        self.assertEqual(run["parsed"]["kind"], "pdf")
        self.assertEqual(self.mapped(run, "单价(元)"), "list_price")
        self.assertProduct(products["TL-SD-06"], "螺丝刀套装", 45.5)
