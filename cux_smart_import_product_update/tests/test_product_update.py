import base64

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.cux_smart_import.tests import fixtures

HEADER = ["商品名称", "产品编码", "图片", "售价"]
KEY = "default_code,name"
PRINTER = "中电鼎润 DR-810 标签打印机（计价单位：台）蓝色"
# the same name as written in another file: half-width brackets and colon, spaces
PRINTER_OTHER_FILE = "中电鼎润  DR-810 标签打印机 (计价单位: 台) 蓝色"


@tagged("post_install", "-at_install")
class TestProductUpdate(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Engine = cls.env["cux.smart.import.engine"]
        cls.Paste = cls.env["cux.paste.engine"]
        cls.Product = cls.env["product.template"]
        cls.printer = cls.Product.create({
            "name": PRINTER, "default_code": "UPD-810", "list_price": 1, "standard_price": 1,
        })
        cls.masung = cls.Product.create({"name": "MASUNG MS-150 便携式标签打印机", "default_code": "UPD-150"})

    def run_import(self, rows, pictures=None, mode="upsert", key_field=KEY):
        """Do what the dialog does: parse, analyze, resolve, import."""
        content = fixtures.floating_xlsx(rows, pictures or {})
        parsed = self.Engine.parse("product.template", "catalog.xlsx", base64.b64encode(content).decode())
        sheet = parsed["sheets"][0]
        header_row = sheet["header_row"]
        rows = sheet["rows"][header_row:]
        analysis = self.Engine.analyze("product.template", rows, True)
        mapping = analysis["mapping"]
        self.assertEqual(mapping[:2], ["name", "default_code"])
        resolved = self.Paste.with_context(cux_smart_import=True).resolve("product.template", rows[1:], mapping)
        items = []
        for index, row in enumerate(resolved["rows"]):
            if row["status"] not in ("ok", "warning"):
                continue
            values = {
                mapping[int(col)]: cell["value"]
                for col, cell in row["cells"].items()
                if cell["value"] is not None and mapping[int(col)]
            }
            items.append({"row": header_row + 1 + index, "values": values})
        result = self.Engine.import_rows(
            parsed["job_id"], 0, header_row, items,
            {"mode": mode, "key_field": key_field, "sheet_name": sheet["name"]},
        )
        return result, self.env["cux.smart.import.job"].browse(parsed["job_id"])

    def test_key_fields(self):
        keys = self.Engine.get_target("product.template")["key_fields"]
        self.assertEqual(keys[0]["name"], KEY, "the internal reference and the name together come first")
        self.assertIn("default_code", [key["name"] for key in keys])
        self.assertEqual(self.Engine.get_target("product.product")["key_fields"][0]["name"], KEY)

    def test_update_by_code_and_name(self):
        rows = [
            HEADER,
            [PRINTER_OTHER_FILE, "UPD-810", "", "3422.23"],
            ["中电鼎润 300mm*25m 标签胶贴", "UPD-045", "", "1813.11"],
        ]
        result, job = self.run_import(rows)
        self.assertFalse(result["errors"])
        self.assertEqual((result["created"], result["updated"]), (1, 1))
        self.assertEqual(self.printer.list_price, 3422.23)
        self.assertEqual(self.printer.name, PRINTER, "the name of the product is kept as it is")
        self.assertEqual(job.updated_ids, self.printer.ids)
        self.assertEqual(job.key_field, KEY)
        created = self.Product.search([("default_code", "=", "UPD-045")])
        self.assertEqual(created.name, "中电鼎润 300mm*25m 标签胶贴")

    def test_archived_products_are_updated(self):
        self.printer.active = False
        result, _job = self.run_import([HEADER, [PRINTER, "UPD-810", "", "5"]])
        self.assertEqual((result["created"], result["updated"]), (0, 1))
        self.assertEqual(self.printer.list_price, 5)

    def test_conflicts_are_not_imported(self):
        rows = [
            HEADER,
            ["中电鼎润 DR-510 标牌打印机", "UPD-810", "", "50000"],  # the code of another name
            [self.masung.name, "UPD-151", "", "236"],  # the name of another code
        ]
        result, job = self.run_import(rows)
        self.assertEqual((result["created"], result["updated"]), (0, 0))
        self.assertEqual([error["row"] for error in result["errors"]], [1, 2])
        self.assertIn(PRINTER, result["errors"][0]["message"])
        self.assertIn("UPD-150", result["errors"][1]["message"])
        self.assertEqual(self.printer.list_price, 1)
        self.assertFalse(self.Product.search([("default_code", "=", "UPD-151")]))
        self.assertEqual(job.error_count, 2)

        nameless = self.Product.create({"name": "MASUNG MS-TDH150 色带"})
        result, _job = self.run_import([HEADER, [nameless.name, "UPD-034", "", "236"]])
        self.assertEqual(result["created"], 0)
        self.assertEqual(len(result["errors"]), 1, "a product with the same name and no reference")

    def test_update_only(self):
        rows = [
            HEADER,
            [PRINTER, "UPD-810", "", "3870.24"],
            ["新产品", "UPD-999", "", "10"],
            ["没有编码的产品", "", "", "10"],
        ]
        result, job = self.run_import(rows, mode="update")
        self.assertEqual((result["created"], result["updated"]), (0, 1))
        self.assertEqual(self.printer.list_price, 3870.24)
        self.assertEqual([error["row"] for error in result["errors"]], [2, 3])
        self.assertFalse(self.Product.search([("name", "in", ["新产品", "没有编码的产品"])]))
        self.assertEqual(job.mode, "update")

    def test_update_only_by_one_field(self):
        """The update mode works with the other keys too: the name is then
        written like any other value."""
        rows = [HEADER, ["MASUNG MS-150 便携式热转印标签打印机", "UPD-150", "", "4148"], ["Other", "UPD-404", "", "1"]]
        result, _job = self.run_import(rows, mode="update", key_field="default_code")
        self.assertEqual((result["created"], result["updated"], len(result["errors"])), (0, 1, 1))
        self.assertEqual(self.masung.name, "MASUNG MS-150 便携式热转印标签打印机")
        self.assertIn("UPD-404", result["errors"][0]["message"])

    def test_unknown_key(self):
        content = fixtures.floating_xlsx([HEADER, [PRINTER, "UPD-810", "", "1"]], {})
        parsed = self.Engine.parse("product.template", "x.xlsx", base64.b64encode(content).decode())
        for key_field in ("list_price", False):
            with self.assertRaises(UserError):
                self.Engine.import_rows(parsed["job_id"], 0, 0, [], {"mode": "update", "key_field": key_field})
