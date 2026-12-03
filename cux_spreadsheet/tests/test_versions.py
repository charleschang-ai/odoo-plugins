import json

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.cux_spreadsheet.models.cux_spreadsheet_version import MAX_AUTO_VERSIONS


def sheet_data(name):
    return json.dumps({"version": "18.4.2", "sheets": [{"id": "s1", "name": name}]})


@tagged("post_install", "-at_install")
class TestCuxSpreadsheetVersions(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.editor = new_test_user(cls.env, "cux_version_editor", groups="base.group_user,base.group_partner_manager")
        cls.editor2 = new_test_user(cls.env, "cux_version_editor2", groups="base.group_user,base.group_partner_manager")
        cls.reader = new_test_user(cls.env, "cux_version_reader", groups="base.group_user")
        cls.partner = cls.env["res.partner"].create({"name": "版本测试客户"})
        cls.sheet = cls.env["cux.spreadsheet"].create({
            "name": "报价",
            "res_model": "res.partner",
            "res_id": cls.partner.id,
            "spreadsheet_data": sheet_data("v1"),
        })
        cls.Version = cls.env["cux.spreadsheet.version"]

    def versions(self):
        return self.Version.search([("spreadsheet_id", "=", self.sheet.id)])

    def age_versions(self, minutes):
        self.env.cr.execute(
            "UPDATE cux_spreadsheet_version SET create_date = create_date - %s * interval '1 minute' "
            "WHERE spreadsheet_id = %s", (minutes, self.sheet.id))
        self.env.invalidate_all()

    def snapshot(self, user, name, parent):
        next_id = f"snap-{name}"
        accepted = self.sheet.with_user(user).dispatch_spreadsheet_message({
            "type": "SNAPSHOT", "serverRevisionId": parent, "nextRevisionId": next_id,
            "data": json.loads(sheet_data(name)),
        })
        self.assertTrue(accepted)
        return next_id

    def test_versions_of_an_editing_session(self):
        as_editor = self.sheet.with_user(self.editor)
        as_editor.join_session()
        self.assertEqual(self.versions().mapped("kind"), ["session"])
        self.assertEqual(json.loads(self.versions()._get_data())["sheets"][0]["name"], "v1")
        # opening it again, or snapshots within half an hour: no new version
        as_editor.join_session()
        parent = self.snapshot(self.editor, "v2", "START_REVISION")
        self.assertEqual(len(self.versions()), 1)
        # a long session keeps a version (of its snapshot) every half hour
        self.age_versions(31)
        self.snapshot(self.editor, "v3", parent)
        self.assertEqual(self.versions()[0].kind, "auto")
        self.assertEqual(json.loads(self.versions()[0]._get_data())["sheets"][0]["name"], "v3")
        # nothing changed since the last version: no duplicate
        self.sheet.with_user(self.editor2).join_session()
        self.assertEqual(len(self.versions()), 2)

    def test_named_version_and_restore(self):
        as_editor = self.sheet.with_user(self.editor)
        saved = as_editor.action_save_version("  发给客户的版本  ")
        version = self.Version.browse(saved["id"])
        self.assertEqual((version.kind, version.name), ("manual", "发给客户的版本"))
        self.sheet.spreadsheet_data = sheet_data("changed")
        listed = as_editor.get_versions()
        self.assertEqual(listed[0]["name"], "发给客户的版本")
        preview = version.with_user(self.reader).get_preview()
        self.assertTrue(preview["readonly"])
        self.assertFalse(preview["can_restore"])
        self.assertEqual(preview["data"]["sheets"][0]["name"], "v1")

        version.with_user(self.editor).action_restore()
        self.assertEqual(json.loads(self.sheet.spreadsheet_data)["sheets"][0]["name"], "v1")
        before_restore = self.versions().filtered(lambda v: v.kind == "restore")
        self.assertEqual(json.loads(before_restore._get_data())["sheets"][0]["name"], "changed")

    def test_access(self):
        version = self.Version.browse(self.sheet.with_user(self.editor).action_save_version("A")["id"])
        self.assertEqual(self.Version.with_user(self.reader).search([("id", "=", version.id)]), version)
        with self.assertRaises(AccessError):
            version.with_user(self.reader).action_restore()
        with self.assertRaises(AccessError):
            self.sheet.with_user(self.reader).action_save_version("B")
        secret = self.env["ir.config_parameter"].create({"key": "cux_spreadsheet.version_test", "value": "1"})
        hidden = self.env["cux.spreadsheet"].create({"name": "Hidden", "res_model": "ir.config_parameter", "res_id": secret.id})
        hidden_version = hidden._create_version("manual", name="x", force=True)
        self.assertFalse(self.Version.with_user(self.reader).search([("id", "=", hidden_version.id)]))
        with self.assertRaises(AccessError):
            hidden_version.with_user(self.reader).get_preview()

    def test_old_automatic_versions_are_removed(self):
        self.sheet._create_version("manual", name="keep", force=True)
        for number in range(MAX_AUTO_VERSIONS + 5):
            self.sheet.spreadsheet_data = sheet_data(f"v{number}")
            self.sheet._create_version("auto")
        versions = self.versions()
        self.assertEqual(len(versions.filtered(lambda v: v.kind != "manual")), MAX_AUTO_VERSIONS)
        self.assertEqual(versions.filtered(lambda v: v.kind == "manual").name, "keep")

    def test_new_spreadsheet_from_the_chatter(self):
        action = self.env["cux.spreadsheet"].with_user(self.editor).action_create_for_record("res.partner", self.partner.id)
        sheet = self.env["cux.spreadsheet"].browse(action["params"]["spreadsheet_id"])
        self.assertEqual((sheet.res_model, sheet.res_id), ("res.partner", self.partner.id))
        self.assertFalse(sheet.source_attachment_id)
        message = self.partner.message_ids[:1]
        self.assertIn(f"/odoo/cux-spreadsheet?spreadsheet_id={sheet.id}", message.body)
        with self.assertRaises(AccessError):
            self.env["cux.spreadsheet"].with_user(self.reader).action_create_for_record("res.partner", self.partner.id)
        with self.assertRaises(UserError):
            self.env["cux.spreadsheet"].with_user(self.editor).action_create_for_record("res.partner", 0)
