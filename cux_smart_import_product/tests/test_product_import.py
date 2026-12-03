import base64

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.cux_smart_import.tests import fixtures

TITLE = [["产品目录"], []]
HEADER = ["品名", "编码", "图片", "售价"]


@tagged("post_install", "-at_install")
class TestProductImport(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Engine = cls.env["cux.smart.import.engine"]
        cls.Paste = cls.env["cux.paste.engine"]
        cls.Product = cls.env["product.template"]
        cls.red = fixtures.png((255, 0, 0), (20, 20))
        cls.blue = fixtures.png((0, 0, 255), (20, 20))

    def run_import(self, content, mode="create", key_field=False, filename="catalog.xlsx"):
        """Do what the dialog does: parse, analyze, resolve, import."""
        target = self.Engine.get_target("product.template")
        parsed = self.Engine.parse("product.template", filename, base64.b64encode(content).decode())
        sheet = parsed["sheets"][0]
        header_row = sheet["header_row"]
        rows = sheet["rows"][header_row:]
        analysis = self.Paste.analyze(
            "product.template", rows, target["candidates"],
            context_key="smart_import", force_header=True,
        )
        mapping = analysis["mapping"]
        resolved = self.Paste.resolve("product.template", rows[1:], mapping)
        items = []
        for index, row in enumerate(resolved["rows"]):
            if row["status"] not in ("ok", "warning"):
                continue
            values = {
                mapping[int(col)]: cell["value"]
                for col, cell in row["cells"].items()
                if cell["value"] is not None
            }
            items.append({"row": header_row + 1 + index, "values": values})
        result = self.Engine.import_rows(
            parsed["job_id"], 0, header_row, items,
            {"mode": mode, "key_field": key_field, "sheet_name": sheet["name"]},
        )
        job = self.env["cux.smart.import.job"].browse(parsed["job_id"])
        return parsed, mapping, result, job

    def test_target(self):
        target = self.Engine.get_target("product.template")
        names = [cand["name"] for cand in target["candidates"]]
        self.assertIn("name", names)
        self.assertIn("list_price", names)
        self.assertTrue(target["images"])
        # other modules may add keys (cux_smart_import_product_update)
        self.assertIn("default_code", [key["name"] for key in target["key_fields"]])
        self.assertIn("product.template", self.Engine._cux_models())
        self.assertIn("product.product", self.Engine._cux_models())

    def test_import_with_floating_pictures(self):
        rows = [HEADER, ["Smart Screw", "SI-M8", "", 1.5], ["Smart Nut", "SI-M6", "", 0.3]]
        content = fixtures.floating_xlsx(rows, {"C4": self.red, "C5": self.blue}, TITLE)
        parsed, mapping, result, job = self.run_import(content)

        sheet = parsed["sheets"][0]
        self.assertEqual(sheet["header_row"], 2, "the title rows are skipped")
        self.assertEqual(set(sheet["images"]), {"3", "4"})
        self.assertTrue(sheet["images"]["3"]["thumb"].startswith("data:image/png;base64,"))
        self.assertEqual(mapping[:2], ["name", "default_code"])
        self.assertEqual(mapping[3], "list_price")

        self.assertEqual((result["created"], result["updated"], result["images"]), (2, 0, 2))
        self.assertFalse(result["errors"])
        screw = self.Product.search([("default_code", "=", "SI-M8")])
        self.assertEqual(screw.name, "Smart Screw")
        self.assertEqual(screw.list_price, 1.5)
        self.assertTrue(screw.image_1920)
        self.assertEqual(job.state, "done")
        self.assertEqual(job.created_count, 2)
        self.assertEqual(job.header_row, 3)
        self.assertEqual(sorted(job.created_ids), sorted(self.Product.search([("default_code", "in", ["SI-M8", "SI-M6"])]).ids))

    def test_import_wps_and_excel365_pictures(self):
        rows = [HEADER, ["WPS Screw", "SI-W1", '=DISPIMG("ID_1",1)', 2]]
        _parsed, _mapping, result, _job = self.run_import(fixtures.wps_xlsx(rows, {"ID_1": self.red}, TITLE))
        self.assertEqual(result["images"], 1)
        self.assertTrue(self.Product.search([("default_code", "=", "SI-W1")]).image_1920)

        rows = [HEADER, ["Excel Screw", "SI-E1", "x", 2]]
        _parsed, _mapping, result, _job = self.run_import(fixtures.excel365_xlsx(rows, {"C4": self.blue}, TITLE))
        self.assertEqual(result["images"], 1)
        self.assertTrue(self.Product.search([("default_code", "=", "SI-E1")]).image_1920)

    def test_update_existing_products(self):
        existing = self.Product.create({"name": "Old Screw", "default_code": "SI-U1", "list_price": 1})
        rows = [HEADER, ["New Screw", "SI-U1", "", 9.5], ["Other", "SI-U2", "", 3]]
        content = fixtures.floating_xlsx(rows, {"C4": self.red}, TITLE)
        _parsed, _mapping, result, job = self.run_import(content, mode="upsert", key_field="default_code")
        self.assertEqual((result["created"], result["updated"]), (1, 1))
        self.assertEqual(existing.name, "New Screw")
        self.assertEqual(existing.list_price, 9.5)
        self.assertTrue(existing.image_1920, "the picture of the row updates the product")
        self.assertEqual(job.updated_ids, existing.ids)

    def test_undo(self):
        existing = self.Product.create({"name": "Kept", "default_code": "SI-K1"})
        rows = [HEADER, ["Kept", "SI-K1", "", 5], ["Created", "SI-K2", "", 3]]
        content = fixtures.floating_xlsx(rows, {}, TITLE)
        _parsed, _mapping, _result, job = self.run_import(content, mode="upsert", key_field="default_code")
        created = self.Product.browse(job.created_ids)
        self.assertEqual(created.default_code, "SI-K2")
        self.Engine.undo(job.id)
        self.assertFalse(created.exists())
        self.assertTrue(existing.exists(), "updated records are not deleted")
        self.assertEqual(job.state, "undone")
        with self.assertRaises(UserError):
            job.action_undo()

    def test_rows_without_name_are_errors(self):
        rows = [HEADER, ["", "SI-X1", "", 5]]
        content = fixtures.floating_xlsx(rows, {}, TITLE)
        parsed = self.Engine.parse("product.template", "x.xlsx", base64.b64encode(content).decode())
        job_id = parsed["job_id"]
        result = self.Engine.import_rows(job_id, 0, 2, [{"row": 3, "values": {"default_code": "SI-X1"}}])
        self.assertEqual(result["created"], 0)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["errors"][0]["row"], 3)

    def test_unreadable_file(self):
        with self.assertRaises(UserError):
            self.Engine.parse("product.template", "x.xlsx", base64.b64encode(b"not a file").decode())
        with self.assertRaises(UserError):
            self.Engine.parse("res.partner", "x.xlsx", base64.b64encode(b"x").decode())
