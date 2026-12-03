import json
from unittest.mock import MagicMock, patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


def revision(parent, next_id, value="x", client="c1"):
    return {
        "type": "REMOTE_REVISION",
        "version": 1,
        "serverRevisionId": parent,
        "nextRevisionId": next_id,
        "clientId": client,
        "commands": [{"type": "UPDATE_CELL", "sheetId": "s1", "col": 0, "row": 0, "content": value}],
    }


@tagged("post_install", "-at_install")
class TestCuxSpreadsheetCollaboration(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.editor = new_test_user(cls.env, "cux_collab_editor", groups="base.group_user,base.group_partner_manager")
        cls.editor2 = new_test_user(cls.env, "cux_collab_editor2", groups="base.group_user,base.group_partner_manager")
        cls.reader = new_test_user(cls.env, "cux_collab_reader", groups="base.group_user")
        cls.partner = cls.env["res.partner"].create({"name": "协同测试客户"})
        cls.sheet = cls.env["cux.spreadsheet"].create({
            "name": "协同",
            "res_model": "res.partner",
            "res_id": cls.partner.id,
        })

    def sent_messages(self):
        """Messages sent to the editors of the spreadsheet (bus notifications
        waiting for the commit)."""
        values = self.env.cr.precommit.data.get("bus.bus.values", [])
        return [
            payload["message"] for channel, kind, payload in values
            if kind == "cux_spreadsheet/message" and tuple(channel[1:]) == ("cux.spreadsheet", self.sheet.id)
        ]

    def test_revisions_follow_each_other(self):
        as_editor = self.sheet.with_user(self.editor)
        as_editor2 = self.sheet.with_user(self.editor2)
        self.assertEqual(self.sheet.current_revision_uuid, "START_REVISION")
        self.assertTrue(as_editor.dispatch_spreadsheet_message(revision("START_REVISION", "r1", "A")))
        # made on the same state at the same time: refused, its editor sends it again
        self.assertFalse(as_editor2.dispatch_spreadsheet_message(revision("START_REVISION", "r2", "B", "c2")))
        self.assertTrue(as_editor2.dispatch_spreadsheet_message(revision("r1", "r2", "B", "c2")))
        self.assertEqual(self.sheet.current_revision_uuid, "r2")
        session = self.sheet.with_user(self.reader).join_session()
        self.assertEqual([m["nextRevisionId"] for m in session["revisions"]], ["r1", "r2"])
        self.assertTrue(session["readonly"])
        # every accepted message goes to the editors through the bus
        sent = [m["nextRevisionId"] for m in self.sent_messages() if m.get("nextRevisionId")]
        self.assertEqual(sent, ["r1", "r2"])

    def test_undo_redo_and_positions(self):
        as_editor = self.sheet.with_user(self.editor)
        as_editor.dispatch_spreadsheet_message(revision("START_REVISION", "r1"))
        self.assertTrue(as_editor.dispatch_spreadsheet_message({
            "type": "REVISION_UNDONE", "serverRevisionId": "r1", "nextRevisionId": "u1", "undoneRevisionId": "r1"}))
        self.assertTrue(as_editor.dispatch_spreadsheet_message({
            "type": "REVISION_REDONE", "serverRevisionId": "u1", "nextRevisionId": "d1", "redoneRevisionId": "r1"}))
        count = len(self.sheet.revision_ids)
        self.assertTrue(as_editor.dispatch_spreadsheet_message({
            "type": "CLIENT_MOVED", "client": {"id": "c1", "name": "A", "position": {"sheetId": "s1", "col": 1, "row": 1}}}))
        self.assertEqual(len(self.sheet.revision_ids), count, "positions are relayed, not kept")
        with self.assertRaises(UserError):
            as_editor.dispatch_spreadsheet_message({"type": "SOMETHING_ELSE"})

    def test_snapshot_replaces_the_revisions(self):
        as_editor = self.sheet.with_user(self.editor)
        as_editor.dispatch_spreadsheet_message(revision("START_REVISION", "r1"))
        data = {"version": "18.4.2", "sheets": [{"id": "s1", "name": "协同", "cells": {"A1": "A"}}]}
        self.assertFalse(as_editor.dispatch_spreadsheet_message({
            "type": "SNAPSHOT", "serverRevisionId": "START_REVISION", "nextRevisionId": "snap", "data": data}))
        self.assertTrue(as_editor.dispatch_spreadsheet_message({
            "type": "SNAPSHOT", "serverRevisionId": "r1", "nextRevisionId": "snap", "data": data}))
        self.assertFalse(self.sheet.revision_ids)
        stored = json.loads(self.sheet.spreadsheet_data)
        self.assertEqual((stored["revisionId"], stored["sheets"][0]["cells"]), ("snap", {"A1": "A"}))
        # the snapshot is a version (at most one automatic version per half hour)
        self.assertEqual(self.sheet.version_ids[:1].kind, "auto")
        session = as_editor.join_session()
        self.assertEqual(session["revisions"], [])
        last = self.sent_messages()[-1]
        self.assertEqual((last["type"], last["serverRevisionId"], last["nextRevisionId"]), ("SNAPSHOT_CREATED", "r1", "snap"))

    def test_old_content_is_realigned(self):
        """Content saved before the collaborative editing starts from its own revision id."""
        self.sheet.spreadsheet_data = json.dumps({"revisionId": "old-id", "sheets": [{"id": "s1", "name": "x"}]})
        self.sheet.with_user(self.editor).join_session()
        self.assertEqual(self.sheet.current_revision_uuid, "old-id")
        self.assertTrue(self.sheet.with_user(self.editor).dispatch_spreadsheet_message(revision("old-id", "r1")))

    def test_restore_resets_the_session(self):
        as_editor = self.sheet.with_user(self.editor)
        version = self.env["cux.spreadsheet.version"].browse(as_editor.action_save_version("V1")["id"])
        as_editor.dispatch_spreadsheet_message(revision("START_REVISION", "r1"))
        # from the form view, with changes not merged yet: refused
        with self.assertRaises(UserError):
            version.with_user(self.editor).action_restore()
        current = json.dumps({"sheets": [{"id": "s1", "name": "now"}]})
        version.with_user(self.editor).action_restore(current_data=current)
        self.assertFalse(self.sheet.revision_ids)
        self.assertNotEqual(self.sheet.current_revision_uuid, "r1")
        self.assertEqual(json.loads(self.sheet.spreadsheet_data)["revisionId"], self.sheet.current_revision_uuid)
        backup = self.sheet.version_ids.filtered(lambda v: v.kind == "restore")
        self.assertEqual(json.loads(backup._get_data())["sheets"][0]["name"], "now")
        reload = self.sent_messages()[-1]
        self.assertEqual(reload["type"], "CUX_RELOAD")
        with self.assertRaises(AccessError):
            version.with_user(self.reader).action_restore(current_data=current)

    def test_bus_channel_needs_read_access(self):
        secret = self.env["ir.config_parameter"].create({"key": "cux_spreadsheet.channel_test", "value": "1"})
        hidden = self.env["cux.spreadsheet"].create({"name": "Hidden", "res_model": "ir.config_parameter", "res_id": secret.id})
        mock_wsrequest = MagicMock()
        mock_wsrequest.session.uid = self.reader.id
        with patch("odoo.addons.bus.models.ir_websocket.wsrequest", new=mock_wsrequest):
            channels = self.env["ir.websocket"].with_user(self.reader)._build_bus_channel_list(
                [f"cux_spreadsheet_{self.sheet.id}", f"cux_spreadsheet_{hidden.id}"])
        sheets = [c for c in channels if getattr(c, "_name", None) == "cux.spreadsheet"]
        self.assertEqual(sheets, [self.sheet])
        self.assertFalse([c for c in channels if isinstance(c, str) and c.startswith("cux_spreadsheet_")])

    def test_thumbnail_and_blank_spreadsheet(self):
        self.sheet.with_user(self.editor).save_thumbnail("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        self.assertTrue(self.sheet.thumbnail)
        with self.assertRaises(AccessError):
            self.sheet.with_user(self.reader).save_thumbnail("iVBORw0KGgo=")
        sheet_id = self.env["cux.spreadsheet"].with_user(self.reader).action_create_blank("  我的表格 ")
        blank = self.env["cux.spreadsheet"].browse(sheet_id)
        self.assertEqual((blank.name, blank.res_model, blank.create_uid), ("我的表格", False, self.reader))
