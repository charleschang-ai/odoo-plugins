import json

from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from .common import make_xlsx


@tagged("post_install", "-at_install")
class TestImportXlsx(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, "cux_import_user", groups="base.group_user")
        cls.other = new_test_user(cls.env, "cux_import_other", groups="base.group_user")
        cls.Sheet = cls.env["cux.spreadsheet"]

    def test_import_makes_a_private_spreadsheet(self):
        raw = make_xlsx(with_image=True, with_comment=True)
        sheet_id = self.Sheet.with_user(self.user).import_xlsx_file("2027 报价单.xlsx", raw)
        sheet = self.Sheet.browse(sheet_id)
        self.assertEqual(sheet.name, "2027 报价单")
        self.assertFalse(sheet.res_model)
        self.assertEqual(sheet.create_uid, self.user)
        self.assertIn("comments", sheet.import_notes)
        # the file is kept as the source file of the spreadsheet
        source = sheet.source_attachment_id
        self.assertEqual((source.name, source.res_model, source.res_id), ("2027 报价单.xlsx", sheet._name, sheet.id))
        self.assertEqual(bytes(source.raw), raw)
        data = json.loads(sheet.spreadsheet_data)
        self.assertIn("<t>'0012193038</t>", data["xl/sharedStrings.xml"])
        self.assertTrue(data["xl/media/image1.png"]["imageSrc"].startswith("/web/image/"))
        # only its creator sees it, and may replace its source file
        self.assertFalse(self.Sheet.with_user(self.other).search([("id", "=", sheet_id)]))
        self.assertTrue(sheet.with_user(self.user).join_session()["can_replace_source"])

    def test_bad_files_are_refused(self):
        with self.assertRaises(UserError):
            self.Sheet.with_user(self.user).import_xlsx_file("旧文件.xls", b"\xd0\xcf\x11\xe0 old excel")
        with self.assertRaises(UserError):
            self.Sheet.with_user(self.user).import_xlsx_file("坏文件.xlsx", b"PK not really a zip")


@tagged("post_install", "-at_install")
class TestImportXlsxRoute(HttpCase):

    def test_upload_route(self):
        new_test_user(self.env, "cux_import_http", password="cux_import_http_pw", groups="base.group_user")
        self.authenticate("cux_import_http", "cux_import_http_pw")
        response = self.url_open(
            "/cux_spreadsheet/import_xlsx",
            data={"csrf_token": self.csrf_token()},
            files={"ufile": ("价格表.xlsx", make_xlsx(), "application/octet-stream")},
        )
        response.raise_for_status()
        sheet = self.env["cux.spreadsheet"].browse(response.json()["spreadsheet_id"])
        self.assertEqual(sheet.name, "价格表")
        response = self.url_open(
            "/cux_spreadsheet/import_xlsx",
            data={"csrf_token": self.csrf_token()},
            files={"ufile": ("notes.txt", b"hello", "text/plain")},
        )
        self.assertIn("message", response.json())
        self.assertNotIn("spreadsheet_id", response.json())
