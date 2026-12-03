import io
import json
import zipfile

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import make_wps_xlsx, make_xlsx, xlsx_parts_as_files

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@tagged("post_install", "-at_install")
class TestCuxSpreadsheet(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.editor = new_test_user(cls.env, "cux_sheet_editor", groups="base.group_user,base.group_partner_manager")
        cls.editor2 = new_test_user(cls.env, "cux_sheet_editor2", groups="base.group_user,base.group_partner_manager")
        cls.reader = new_test_user(cls.env, "cux_sheet_reader", groups="base.group_user")
        cls.partner = cls.env["res.partner"].create({"name": "义乌演示文具有限公司"})
        cls.attachment = cls.env["ir.attachment"].create({
            "name": "报价单.xlsx",
            "raw": make_xlsx(with_image=True, with_comment=True),
            "mimetype": XLSX,
            "res_model": "res.partner",
            "res_id": cls.partner.id,
        })
        cls.Sheet = cls.env["cux.spreadsheet"]

    def open_as(self, user, attachment=None):
        return self.Sheet.with_user(user).action_open_attachment((attachment or self.attachment).id)

    def test_open_attachment_makes_a_spreadsheet_once(self):
        source_before = bytes(self.attachment.raw)
        action = self.open_as(self.editor)
        sheet = self.Sheet.browse(action["params"]["spreadsheet_id"])
        self.assertEqual(sheet.name, "报价单")
        self.assertEqual((sheet.res_model, sheet.res_id), ("res.partner", self.partner.id))
        self.assertEqual(sheet.source_attachment_id, self.attachment)
        self.assertIn("comments", sheet.import_notes)
        data = json.loads(sheet.spreadsheet_data)
        self.assertIn("[Content_Types].xml", data)
        self.assertIn("<t>'0012193038</t>", data["xl/sharedStrings.xml"])
        image = data["xl/media/image1.png"]["imageSrc"]
        image_attachment = self.env["ir.attachment"].browse(int(image.rsplit("/", 1)[1]))
        self.assertEqual((image_attachment.res_model, image_attachment.res_id), (sheet._name, sheet.id))
        # the source file is left as it was
        self.assertEqual(bytes(self.attachment.raw), source_before)
        again = self.open_as(self.editor2)
        self.assertEqual(again["params"], {"spreadsheet_id": sheet.id})

    def test_wps_cell_pictures(self):
        wps = self.attachment.copy({"name": "商品清单.xlsx", "raw": make_wps_xlsx(media_name="wps1.png")})
        sheet = self.Sheet.browse(self.open_as(self.editor, wps)["params"]["spreadsheet_id"])
        self.assertEqual(sheet.import_notes, ["wps_cell_images", "wps_cell_images_left"])
        data = json.loads(sheet.spreadsheet_data)
        self.assertIn("xl/drawings/drawing1.xml", data)
        self.assertTrue(data["xl/media/image_cux1.png"]["imageSrc"].startswith("/web/image/"))
        self.assertNotIn("xl/media/wps1.png", data)

    def test_reader_gets_a_preview(self):
        action = self.open_as(self.reader)
        self.assertEqual(action["params"], {"attachment_id": self.attachment.id})
        self.assertFalse(self.Sheet.search_count([("source_attachment_id", "=", self.attachment.id)]))
        preview = self.Sheet.with_user(self.reader).get_attachment_preview(self.attachment.id)
        self.assertTrue(preview["readonly"])
        self.assertTrue(preview["data"]["xl/media/image1.png"]["imageSrc"].startswith("data:image/png;base64,"))
        self.assertTrue(preview["notes"])

    def test_access_follows_the_document(self):
        sheet = self.Sheet.browse(self.open_as(self.editor)["params"]["spreadsheet_id"])
        as_reader = sheet.with_user(self.reader)
        self.assertEqual(self.Sheet.with_user(self.reader).search([("id", "=", sheet.id)]), as_reader)
        session = as_reader.join_session()
        self.assertTrue(session["readonly"])
        self.assertFalse(session["can_edit"])
        with self.assertRaises(AccessError):
            as_reader.dispatch_spreadsheet_message({
                "type": "REMOTE_REVISION", "serverRevisionId": "START_REVISION", "nextRevisionId": "r1",
                "clientId": "c", "commands": [],
            })
        # a reader may still show where it looks
        self.assertTrue(as_reader.dispatch_spreadsheet_message({"type": "CLIENT_JOINED", "client": {"id": "c"}}))
        # a document the user can't read at all hides the spreadsheet
        secret = self.env["ir.config_parameter"].create({"key": "cux_spreadsheet.test", "value": "1"})
        hidden = self.Sheet.create({"name": "Hidden", "res_model": "ir.config_parameter", "res_id": secret.id})
        self.assertFalse(self.Sheet.with_user(self.reader).search([("id", "=", hidden.id)]))
        self.assertTrue(self.Sheet.search([("id", "=", hidden.id)]))
        with self.assertRaises(AccessError):
            hidden.with_user(self.reader).join_session()

    def test_import_notes_of_the_browser(self):
        sheet = self.Sheet.browse(self.open_as(self.editor)["params"]["spreadsheet_id"]).with_user(self.editor)
        session = sheet.join_session()
        self.assertTrue(session["is_xlsx_data"])
        sheet.add_import_notes(["Every text is shown in Arial.", "Every text is shown in Arial."])
        self.assertEqual(sheet.import_notes, ["comments", "Every text is shown in Arial."])
        self.assertIn("Comments are not kept.", sheet.with_context(lang="en_US").import_notes_text)
        # the editor that converted the file saves it as a snapshot
        data = {"version": "18.4.2", "sheets": [{"id": "s1", "name": "报价"}]}
        self.assertTrue(sheet.dispatch_spreadsheet_message({
            "type": "SNAPSHOT", "serverRevisionId": "START_REVISION", "nextRevisionId": "snap-1", "data": data,
        }))
        session = sheet.join_session()
        self.assertFalse(session["is_xlsx_data"])
        self.assertEqual(session["data"]["revisionId"], "snap-1")

    def test_export_as_new_file_and_replace(self):
        sheet = self.Sheet.browse(self.open_as(self.editor)["params"]["spreadsheet_id"]).with_user(self.editor)
        files = xlsx_parts_as_files(make_xlsx())
        sheet_part = next(f for f in files if f["path"] == "xl/worksheets/sheet1.xml")
        sheet_part["content"] = sheet_part["content"].replace(
            "</worksheet>", '<dataValidations><dataValidation errorStyle="" sqref="A1" type="list"/></dataValidations></worksheet>')

        new = sheet.action_export_xlsx(files, "new")
        attachment = self.env["ir.attachment"].browse(new["id"])
        self.assertEqual(attachment.name, "报价单_v2.xlsx")
        self.assertEqual((attachment.res_model, attachment.res_id), ("res.partner", self.partner.id))
        with zipfile.ZipFile(io.BytesIO(bytes(attachment.raw))) as package:
            self.assertNotIn('errorStyle=""', package.read("xl/worksheets/sheet1.xml").decode())
        self.assertIn(attachment, self.partner.message_ids[:1].attachment_ids)
        self.assertEqual(sheet.action_export_xlsx(files, "new")["name"], "报价单_v3.xlsx")

        before = bytes(self.attachment.raw)
        sheet.action_export_xlsx(files, "replace")
        self.assertNotEqual(bytes(self.attachment.raw), before)
        self.assertEqual(len(sheet.backup_attachment_ids), 1)
        self.assertEqual(bytes(sheet.backup_attachment_ids.raw), before)

    def test_reader_cannot_export_or_replace(self):
        sheet = self.Sheet.browse(self.open_as(self.editor)["params"]["spreadsheet_id"])
        files = xlsx_parts_as_files(make_xlsx())
        with self.assertRaises(AccessError):
            sheet.with_user(self.reader).action_export_xlsx(files, "replace")
        with self.assertRaises(AccessError):
            sheet.with_user(self.reader).action_export_xlsx(files, "new")

    def test_blank_spreadsheet_is_private(self):
        mine = self.Sheet.with_user(self.editor).create({"name": "草稿"})
        self.assertEqual(self.Sheet.with_user(self.editor).search([("id", "=", mine.id)]), mine)
        self.assertFalse(self.Sheet.with_user(self.editor2).search([("id", "=", mine.id)]))
        with self.assertRaises(UserError):
            mine.action_export_xlsx(xlsx_parts_as_files(make_xlsx()), "new")

    def test_bad_files(self):
        broken = self.attachment.copy({"name": "坏文件.xlsx", "raw": b"PK not really"})
        with self.assertRaises(UserError):
            self.open_as(self.editor, broken)
        text = self.attachment.copy({"name": "notes.txt", "raw": b"hello", "mimetype": "text/plain"})
        with self.assertRaises(UserError):
            self.open_as(self.editor, text)

    def test_unlink_removes_its_attachments(self):
        sheet = self.Sheet.browse(self.open_as(self.editor)["params"]["spreadsheet_id"])
        own = self.env["ir.attachment"].search([("res_model", "=", sheet._name), ("res_id", "=", sheet.id)])
        self.assertTrue(own)
        sheet.with_user(self.editor).unlink()
        self.assertFalse(own.exists())
        self.assertTrue(self.attachment.exists())
