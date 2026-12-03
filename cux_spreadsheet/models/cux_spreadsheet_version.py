import hashlib
import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import BinaryBytes

# automatic versions kept per spreadsheet (named versions are always kept)
MAX_AUTO_VERSIONS = 50


def data_checksum(data):
    return hashlib.sha1((data or "").encode()).hexdigest()


class CuxSpreadsheetVersion(models.Model):
    """A saved state of an online spreadsheet, to look at or go back to.

    Versions are made on their own: when somebody starts editing (the state
    before their changes), every half hour of a long editing session, and
    before a version is restored. Users can also save a named version.
    """

    _name = "cux.spreadsheet.version"
    _description = "Online Spreadsheet Version"
    _order = "create_date desc, id desc"

    spreadsheet_id = fields.Many2one("cux.spreadsheet", required=True, ondelete="cascade", index=True, readonly=True)
    name = fields.Char(readonly=True)
    kind = fields.Selection([
        ("manual", "Saved by hand"),
        ("session", "Before editing"),
        ("auto", "Automatic"),
        ("restore", "Before restoring"),
    ], required=True, readonly=True)
    data = fields.Binary(attachment=True, readonly=True)
    checksum = fields.Char(readonly=True)
    size = fields.Integer("Size (KB)", readonly=True)
    user_id = fields.Many2one("res.users", "Saved by", readonly=True, default=lambda self: self.env.user)

    def _compute_display_name(self):
        kinds = dict(self._fields["kind"]._description_selection(self.env))
        for version in self:
            date = fields.Datetime.context_timestamp(version, version.create_date) if version.create_date else False
            label = version.name or kinds.get(version.kind, "")
            version.display_name = f"{label} ({date.strftime('%Y-%m-%d %H:%M')})" if date else label

    def _get_data(self):
        self.ensure_one()
        return bytes(self.sudo().data or b"").decode()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def get_preview(self):
        """Data of a read-only view of the version."""
        self.ensure_one()
        sheet = self.spreadsheet_id
        sheet.check_access("read")
        data = json.loads(self._get_data() or "{}")
        return {
            "name": _("%(name)s, version of %(version)s", name=sheet.name, version=self.display_name),
            "data": data,
            "readonly": True,
            "is_version": True,
            "version_id": self.id,
            "spreadsheet_id": sheet.id,
            "can_restore": sheet.has_access("write"),
            "notes": [],
            "is_xlsx_data": "[Content_Types].xml" in data,
            **sheet._get_session_context(),
        }

    def action_restore(self, current_data=None):
        """Put the content of this version back in the spreadsheet; the editors
        that have it open reload it.

        :param current_data: the current content as seen by the editor asking
            for the restore (JSON), kept as a version first. Without it, the
            stored content is kept, which is only complete when no change was
            made since the last snapshot.
        """
        self.ensure_one()
        sheet = self.spreadsheet_id
        sheet.check_access("write")
        if current_data is None and sheet.sudo().revision_ids:
            raise UserError(_("This spreadsheet has changes that are not merged yet: open it and restore "
                              "the version from its \"Versions\" button."))
        if current_data is not None:
            json.loads(current_data)
        sheet._create_version("restore", force=True, data=current_data)
        sheet._reset_content(json.loads(self._get_data() or "{}"))
        return True

    def action_open(self):
        self.ensure_one()
        self.spreadsheet_id.check_access("read")
        return {
            "type": "ir.actions.client",
            "tag": "cux_spreadsheet_action",
            "name": self.display_name,
            "params": {"version_id": self.id},
        }


class CuxSpreadsheet(models.Model):
    _inherit = "cux.spreadsheet"

    version_ids = fields.One2many("cux.spreadsheet.version", "spreadsheet_id", "Versions", readonly=True)
    version_count = fields.Integer(compute="_compute_version_count")

    @api.depends("version_ids")
    def _compute_version_count(self):
        for sheet in self:
            sheet.version_count = len(sheet.version_ids)

    def _create_version(self, kind, name=False, force=False, data=None):
        """Keep the current content (or ``data``) as a version, unless it is
        already the content of the last version (``force`` keeps it anyway)."""
        self.ensure_one()
        data = data if data is not None else (self.spreadsheet_data or "")
        checksum = data_checksum(data)
        Version = self.env["cux.spreadsheet.version"].sudo()
        last = Version.search([("spreadsheet_id", "=", self.id)], limit=1)
        if not force and last.checksum == checksum:
            return last
        version = Version.create({
            "spreadsheet_id": self.id,
            "kind": kind,
            "name": name or False,
            "data": BinaryBytes(data.encode()),
            "checksum": checksum,
            "size": max(1, round(len(data.encode()) / 1024)),
            "user_id": self.env.uid,
        })
        old = Version.search([("spreadsheet_id", "=", self.id), ("kind", "!=", "manual")], offset=MAX_AUTO_VERSIONS)
        old.unlink()
        return version

    def action_save_version(self, name=False, data=None):
        """Save the current content as a named version.

        :param data: the content as seen by the editor (JSON); the stored
            content when not given
        """
        self.ensure_one()
        self.check_access("write")
        if data is not None:
            json.loads(data)
        version = self._create_version("manual", name=(name or "").strip() or _("Saved version"),
                                       force=True, data=data)
        return {"id": version.id, "display_name": version.display_name}

    def get_versions(self):
        """The versions listed by the editor."""
        self.ensure_one()
        self.check_access("read")
        kinds = dict(self.env["cux.spreadsheet.version"]._fields["kind"]._description_selection(self.env))
        return [{
            "id": version.id,
            "name": version.name or kinds.get(version.kind),
            "kind": version.kind,
            "date": fields.Datetime.to_string(version.create_date),
            "user": version.user_id.name,
            "size": version.size,
        } for version in self.version_ids.sudo()]

    def action_open_versions(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Versions of %s", self.name),
            "res_model": "cux.spreadsheet.version",
            "view_mode": "list",
            "domain": [("spreadsheet_id", "=", self.id)],
            "context": {"create": False},
        }
