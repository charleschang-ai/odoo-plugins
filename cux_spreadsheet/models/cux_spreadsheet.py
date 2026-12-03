import base64
import json
import logging
import mimetypes
import posixpath
import re
import uuid
from collections import defaultdict
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from ..tools import xlsx_normalizer as xlsx

_logger = logging.getLogger(__name__)

# keep at most one automatic version per this delay (they are made from snapshots)
AUTO_VERSION_DELAY = timedelta(minutes=30)
IMAGE_MARK = "cux_spreadsheet:image"
SOURCE_MARK = "cux_spreadsheet:source"
BACKUP_MARK = "cux_spreadsheet:backup"


class CuxSpreadsheet(models.Model):
    """An online spreadsheet, made from an xlsx attachment or from scratch.

    Opening an xlsx attachment creates a spreadsheet from it and leaves the
    attachment untouched: the spreadsheet keeps the link to the business
    record of the attachment, and its access follows that record (read the
    record to open it, write the record to edit it). Exporting writes a new
    xlsx attachment on the record, or replaces the source one after keeping a
    copy of it.
    """

    _name = "cux.spreadsheet"
    _inherit = ["spreadsheet.mixin"]
    _description = "Online Spreadsheet"
    _order = "write_date desc, id desc"

    name = fields.Char(required=True, default=lambda self: _("Untitled spreadsheet"))
    active = fields.Boolean(default=True)
    res_model = fields.Char("Related Document Model", index=True, readonly=True)
    res_id = fields.Many2oneReference("Related Document ID", model_field="res_model", index=True, readonly=True)
    res_name = fields.Char("Related Document", compute="_compute_res_name")
    source_attachment_id = fields.Many2one(
        "ir.attachment", "Source File", ondelete="set null", index="btree_not_null", readonly=True,
        help="The xlsx attachment the spreadsheet was made from. It is never changed, "
             "unless an export replaces it (a copy of it is kept first).")
    import_notes = fields.Json(
        "Not kept from the file (codes)", readonly=True,
        help="What the online spreadsheet could not keep from the xlsx file it was made from.")
    import_notes_text = fields.Text("Not kept from the file", compute="_compute_import_notes_text")
    export_count = fields.Integer(readonly=True, copy=False)
    current_revision_uuid = fields.Char(
        readonly=True, copy=False, default="START_REVISION",
        help="Id of the last accepted change (or snapshot) of the collaborative session.")
    revision_ids = fields.One2many("cux.spreadsheet.revision", "spreadsheet_id", readonly=True)
    backup_attachment_ids = fields.Many2many(
        "ir.attachment", string="Replaced files", compute="_compute_backup_attachment_ids",
        help="Copies of the source file kept before an export replaced it.")

    res_access_read = fields.Boolean(
        groups=fields.NO_ACCESS, compute=lambda self: self._compute_res_access("read"),
        search=lambda self, operator, value: self._search_res_access("read", operator),
        compute_sudo=True, depends_context=("uid",))
    res_access_write = fields.Boolean(
        groups=fields.NO_ACCESS, compute=lambda self: self._compute_res_access("write"),
        search=lambda self, operator, value: self._search_res_access("write", operator),
        compute_sudo=True, depends_context=("uid",))

    # ------------------------------------------------------------------
    # Access: same as an attachment of the related record
    # ------------------------------------------------------------------

    def _compute_res_access(self, operation):
        user_self = self.sudo(False)
        model_ids = defaultdict(set)
        for sheet in self:
            if sheet.res_model and sheet.res_id:
                model_ids[sheet.res_model].add(sheet.res_id)
        forbidden = set(user_self.env["ir.attachment"]._inaccessible_comodel_records(model_ids, operation))
        is_system = user_self.env.is_system()
        for sheet in self:
            if sheet.res_model and sheet.res_id:
                allowed = (sheet.res_model, sheet.res_id) not in forbidden
            else:
                allowed = is_system or sheet.create_uid.id == user_self.env.uid
            sheet[f"res_access_{operation}"] = allowed

    def _search_res_access(self, operation, operator):
        if operator != "in":
            return NotImplemented
        user_self = self.sudo(False)
        env = user_self.env
        if env.is_system():
            domain = Domain("res_model", "=", False)
        else:
            domain = Domain("res_model", "=", False) & Domain("create_uid", "=", env.uid)
        for (res_model,) in self.sudo().with_context(active_test=False)._read_group(
                [("res_model", "!=", False)], ["res_model"]):
            comodel = env.get(res_model)
            if comodel is None or not comodel.browse().has_access(operation):
                continue
            comodel = comodel.with_context(active_test=False)
            codomain = Domain.TRUE if operation == "read" else comodel._access_domain(operation)
            domain |= Domain("res_model", "=", res_model) & Domain("res_id", "in", comodel._search(codomain))
        return domain

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------

    @api.model
    def _note_labels(self, codes):
        """Explain the codes of ``xlsx_normalizer.scan_unsupported``."""
        labels = {
            "comments": _("Comments are not kept."),
            "wps_cell_images": _("Pictures embedded in cells by WPS are shown as pictures placed on their "
                                 "cells, fitted to them: they are not inside the cells anymore, in the "
                                 "exported file either."),
            "wps_cell_images_left": _("Some WPS cell pictures could not be converted (picture missing, or "
                                      "DISPIMG inside a longer formula): their cells show #NAME?."),
            "wps_functions": _("The WPS function NUMBERSTRING is not computed."),
            "print_settings": _("Print settings (print area, titles, orientation, fit to page, "
                                "header and footer) are not kept."),
            "auto_filter": _("Filters outside of tables are not kept."),
            "rich_text": _("Cells with several formats in their text keep the text only."),
            "shapes": _("Shapes and text boxes are not kept."),
            "sparklines": _("Sparklines are not kept."),
            "external_links": _("Links to other workbooks keep their last values only."),
            "sheet_protection": _("Protected sheets are locked: to edit one, unlock it from the menu "
                                  "of its sheet tab (the password of the file is not asked)."),
        }
        return [labels.get(code, code) for code in codes or []]

    @api.depends("import_notes")
    def _compute_import_notes_text(self):
        for sheet in self:
            sheet.import_notes_text = "\n".join(sheet._note_labels(sheet.import_notes)) or False

    @api.depends("res_model", "res_id")
    def _compute_res_name(self):
        for sheet in self:
            record = sheet._get_related_record()
            sheet.res_name = record.sudo().display_name if record else False

    def _compute_backup_attachment_ids(self):
        attachments = self.env["ir.attachment"].search([
            ("res_model", "=", self._name), ("res_id", "in", self.ids), ("description", "=", BACKUP_MARK),
        ], order="id desc")
        by_sheet = defaultdict(lambda: self.env["ir.attachment"])
        for attachment in attachments:
            by_sheet[attachment.res_id] |= attachment
        for sheet in self:
            sheet.backup_attachment_ids = by_sheet[sheet.id]

    def _get_related_record(self):
        self.ensure_one()
        if not self.res_model or not self.res_id or self.res_model not in self.env:
            return None
        return self.env[self.res_model].browse(self.res_id).exists() or None

    # ------------------------------------------------------------------
    # Opening
    # ------------------------------------------------------------------

    def action_open(self):
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "tag": "cux_spreadsheet_action",
            "name": self.name,
            "params": {"spreadsheet_id": self.id},
        }

    @api.model
    def action_open_attachment(self, attachment_id):
        """Open an xlsx attachment online: the spreadsheet made from it before,
        else a new one made now. A user who may only read the record gets a
        read-only preview of the file instead (nothing is created)."""
        attachment = self.env["ir.attachment"].browse(attachment_id).exists()
        if not attachment:
            raise UserError(_("This file does not exist anymore."))
        attachment.check_access("read")
        if not xlsx.is_xlsx(attachment.mimetype, attachment.name):
            raise UserError(_("Only Excel files (.xlsx) can be opened online."))
        existing = self.search([("source_attachment_id", "=", attachment.id)], limit=1)
        if existing:
            return existing.action_open()
        if not (attachment.res_model and attachment.res_id and attachment.has_access("write")):
            return {
                "type": "ir.actions.client",
                "tag": "cux_spreadsheet_action",
                "name": attachment.name,
                "params": {"attachment_id": attachment.id},
            }
        return self._create_from_attachment(attachment).action_open()

    @api.model
    def action_create_blank(self, name):
        """Create a blank spreadsheet of the user (not linked to a document)."""
        return self.create({"name": (name or "").strip() or _("Untitled spreadsheet")}).id

    @api.model
    def action_create_for_record(self, res_model, res_id):
        """Create a blank spreadsheet on a document (from its chatter), with a
        message linking to it, and open it."""
        if res_model not in self.env or res_model == self._name:
            raise UserError(_("A spreadsheet cannot be created here."))
        record = self.env[res_model].browse(res_id).exists()
        if not record:
            raise UserError(_("Save the document first."))
        record.check_access("write")
        sheet = self.create({
            "name": _("Spreadsheet of %s", record.display_name),
            "res_model": res_model,
            "res_id": record.id,
        })
        if hasattr(record, "message_post"):
            link = Markup('<a href="/odoo/cux-spreadsheet?spreadsheet_id=%s">%s</a>') % (sheet.id, sheet.name)
            record.message_post(body=Markup(_("Created the online spreadsheet %s.")) % link)
        return sheet.action_open()

    @api.model
    def _read_xlsx(self, raw):
        try:
            parts, images = xlsx.unzip_xlsx(raw)
        except xlsx.XlsxFileError as error:
            messages = {
                "not_zip": _("The file is not a valid Excel file (.xlsx). Old .xls files must be "
                             "saved as .xlsx first."),
                "too_many_parts": _("The file is too big to be opened online."),
                "too_big": _("The file is too big to be opened online."),
                "corrupted": _("The file is damaged and cannot be opened online."),
            }
            raise UserError(messages[error.reason]) from error
        notes = xlsx.scan_unsupported(parts)
        stats = xlsx.normalize_parts(parts, images)
        if stats.get("wps_cell_images_left"):
            notes.append("wps_cell_images_left")
        _logger.info("xlsx prepared for the online spreadsheet: %s", stats)
        return parts, images, notes

    @api.model
    @api.model
    def _name_from_file(self, filename):
        return re.sub(r"\.xlsx$", "", filename or "", flags=re.IGNORECASE).strip() or _("Untitled spreadsheet")

    def _fill_from_xlsx(self, parts, images):
        """Store the (corrected) parts of an xlsx file as the content, its
        pictures as attachments of the spreadsheet. The browser converts the
        parts when the spreadsheet is first opened."""
        self.ensure_one()
        for path, content in images.items():
            if "media/image" not in path:
                continue
            image = self.env["ir.attachment"].create({
                "name": posixpath.basename(path),
                "raw": content,
                "res_model": self._name,
                "res_id": self.id,
                "description": IMAGE_MARK,
            })
            parts[path] = {"imageSrc": f"/web/image/{image.id}"}
        self.spreadsheet_data = json.dumps(parts)

    @api.model
    def _create_from_attachment(self, attachment):
        parts, images, notes = self._read_xlsx(bytes(attachment.raw))
        sheet = self.create({
            "name": self._name_from_file(attachment.name),
            "res_model": attachment.res_model,
            "res_id": attachment.res_id,
            "source_attachment_id": attachment.id,
            "import_notes": notes,
        })
        sheet._fill_from_xlsx(parts, images)
        return sheet

    @api.model
    def import_xlsx_file(self, filename, raw):
        """Make a spreadsheet of the user from an uploaded Excel file. The file
        is kept on the spreadsheet as its source file. Return the spreadsheet id."""
        if not xlsx.is_xlsx(None, filename):
            raise UserError(_("Only Excel files (.xlsx) can be imported. Old .xls files must be saved as "
                              ".xlsx first."))
        parts, images, notes = self._read_xlsx(raw)
        sheet = self.create({"name": self._name_from_file(filename), "import_notes": notes})
        source = self.env["ir.attachment"].create({
            "name": filename,
            "raw": raw,
            "mimetype": xlsx.XLSX_MIMETYPES[0],
            "res_model": self._name,
            "res_id": sheet.id,
            "description": SOURCE_MARK,
        })
        sheet.source_attachment_id = source
        sheet._fill_from_xlsx(parts, images)
        return sheet.id

    @api.model
    def get_attachment_preview(self, attachment_id):
        """Data of a read-only preview of an xlsx attachment."""
        attachment = self.env["ir.attachment"].browse(attachment_id).exists()
        if not attachment:
            raise UserError(_("This file does not exist anymore."))
        attachment.check_access("read")
        parts, images, notes = self._read_xlsx(bytes(attachment.raw))
        for path, content in images.items():
            if "media/image" in path:
                mimetype = mimetypes.guess_type(path)[0] or "image/png"
                parts[path] = {"imageSrc": f"data:{mimetype};base64,{base64.b64encode(content).decode()}"}
        return {
            "name": attachment.name,
            "data": parts,
            "readonly": True,
            "is_preview": True,
            "notes": self._note_labels(notes),
            "is_xlsx_data": True,
            **self._get_session_context(),
        }

    @api.model
    def _get_session_context(self):
        return {
            "default_currency": self.env["res.currency"].get_company_currency_for_spreadsheet(),
            "user_locale": self.env["res.lang"]._get_user_spreadsheet_locale(),
        }

    # ------------------------------------------------------------------
    # Collaborative editing (o-spreadsheet protocol, over the bus)
    # ------------------------------------------------------------------
    #
    # Every change made in an editor is a revision message naming the revision
    # it was made on (serverRevisionId) and its own id (nextRevisionId). The
    # server accepts a revision only when it follows the last accepted one,
    # keeps it, and sends it to every editor through the bus (the sender gets
    # it back as acknowledgement). A refused revision is resent by its editor
    # once it has received the one that won. A snapshot replaces the stored
    # content and the revisions it contains. Positions of the other users are
    # only relayed.

    def _bus_channel_name(self):
        return f"cux_spreadsheet_{self.id}"

    def _broadcast(self, message):
        self.ensure_one()
        self.env["bus.bus"]._sendone(self, "cux_spreadsheet/message", {
            "spreadsheet_id": self.id,
            "message": message,
        })

    def _get_revision_messages(self):
        self.ensure_one()
        revisions = self.env["cux.spreadsheet.revision"].sudo().search(
            [("spreadsheet_id", "=", self.id)], order="id")
        return [json.loads(revision.message) for revision in revisions]

    def _lock_for_update(self):
        """Serialize the revisions of a spreadsheet (a concurrent transaction
        waits here, then fails and is retried by the server)."""
        self.env.cr.execute("SELECT id FROM cux_spreadsheet WHERE id = %s FOR NO KEY UPDATE", [self.id])
        self.invalidate_recordset(["current_revision_uuid"])

    def join_session(self):
        """Data to open the spreadsheet: its last snapshot and the revisions
        made since then (replayed by the editor)."""
        self.ensure_one()
        self.check_access("read")
        can_edit = self.has_access("write")
        revisions = self._get_revision_messages()
        data = json.loads(self.spreadsheet_data or "{}")
        if not revisions:
            # the changes start from the stored content (saved before the
            # collaborative editing existed, or written by a restore)
            data_revision = data.get("revisionId") or "START_REVISION"
            if data_revision != self.current_revision_uuid:
                self.sudo().current_revision_uuid = data_revision
            if can_edit:
                # the stored content is up to date: keep what this session starts from
                self._create_version("session")
        source = self.source_attachment_id
        record = self._get_related_record()
        return {
            "id": self.id,
            "name": self.name,
            "data": data,
            "revisions": revisions,
            "readonly": not can_edit,
            "can_edit": can_edit,
            "notes": self._note_labels(self.import_notes),
            "is_xlsx_data": "[Content_Types].xml" in data,
            "res_model": self.res_model if record else False,
            "res_id": self.res_id if record else False,
            "res_name": self.res_name,
            "source_attachment": {"id": source.id, "name": source.name} if source else False,
            "can_replace_source": bool(source and source.has_access("write")),
            "user": {"id": self.env.uid, "name": self.env.user.name},
            **self._get_session_context(),
        }

    def dispatch_spreadsheet_message(self, message):
        """Receive a message of an editor. Return whether it was accepted."""
        self.ensure_one()
        self.check_access("read")
        kind = message.get("type")
        if kind in ("CLIENT_JOINED", "CLIENT_MOVED", "CLIENT_LEFT"):
            self._broadcast(message)
            return True
        if kind not in ("REMOTE_REVISION", "REVISION_UNDONE", "REVISION_REDONE", "SNAPSHOT"):
            raise UserError(_("Unknown spreadsheet message."))
        self.check_access("write")
        self._lock_for_update()
        if message.get("serverRevisionId") != self.current_revision_uuid:
            return False  # made on an older state: the editor sends it again
        next_id = message.get("nextRevisionId")
        if not next_id:
            raise UserError(_("Unknown spreadsheet message."))
        if kind == "SNAPSHOT":
            data = message.get("data") or {}
            data["revisionId"] = next_id
            self.spreadsheet_data = json.dumps(data)
            self.env["cux.spreadsheet.revision"].sudo().search([("spreadsheet_id", "=", self.id)]).unlink()
            self.sudo().current_revision_uuid = next_id
            last_version = self.version_ids[:1]
            if not last_version or fields.Datetime.now() - last_version.create_date > AUTO_VERSION_DELAY:
                self._create_version("auto")
            self._broadcast({
                "type": "SNAPSHOT_CREATED",
                "serverRevisionId": message["serverRevisionId"],
                "nextRevisionId": next_id,
                "version": message.get("version"),
            })
            return True
        self.env["cux.spreadsheet.revision"].sudo().create({
            "spreadsheet_id": self.id,
            "revision_uuid": next_id,
            "parent_uuid": message["serverRevisionId"],
            "message": json.dumps(message),
        })
        self.sudo().current_revision_uuid = next_id
        self._broadcast(message)
        return True

    def save_thumbnail(self, thumbnail):
        """Keep the picture of the spreadsheet shown in the kanban view."""
        self.ensure_one()
        self.check_access("write")
        if not isinstance(thumbnail, str) or len(thumbnail) > 2_000_000:
            raise UserError(_("Unknown spreadsheet message."))
        self.thumbnail = thumbnail
        return True

    def add_import_notes(self, notes):
        """Keep what the browser found lost while converting the xlsx file."""
        self.ensure_one()
        self.check_access("write")
        current = list(self.import_notes or [])
        changed = False
        for note in notes or []:
            if isinstance(note, str) and note not in current:
                current.append(note)
                changed = True
        if changed:
            self.sudo().import_notes = current
        return True

    def _reset_content(self, data):
        """Replace the whole content (restore of a version): drop the
        revisions and make every open editor reload."""
        self.ensure_one()
        self._lock_for_update()
        new_id = str(uuid.uuid4())
        data = dict(data or {})
        data["revisionId"] = new_id
        self.spreadsheet_data = json.dumps(data)
        self.env["cux.spreadsheet.revision"].sudo().search([("spreadsheet_id", "=", self.id)]).unlink()
        self.sudo().current_revision_uuid = new_id
        self._broadcast({"type": "CUX_RELOAD", "reason": "restore", "user": self.env.user.name})

    # ------------------------------------------------------------------
    # Export to xlsx
    # ------------------------------------------------------------------

    def _make_xlsx(self, files):
        return self._zip_xslx_files(xlsx.fix_exported_files(files))

    def _xlsx_file_name(self):
        return f"{self.name}.xlsx"

    def action_export_xlsx(self, files, mode="new"):
        """Write the spreadsheet as an xlsx attachment of the related record.

        :param files: the ``files`` of ``model.exportXLSX()``
        :param mode: ``new`` adds a new attachment (``<name>_v2.xlsx``, ...),
            ``replace`` replaces the content of the source attachment after
            keeping a copy of it on the spreadsheet.
        :return: id and name of the written attachment
        """
        self.ensure_one()
        self.check_access("read")
        content = self._make_xlsx(files)
        record = self._get_related_record()
        Attachment = self.env["ir.attachment"]
        if mode == "replace":
            source = self.source_attachment_id
            if not source:
                raise UserError(_("This spreadsheet was not made from a file: there is no file to replace."))
            source.check_access("write")
            Attachment.create({
                "name": source.name,
                "raw": bytes(source.raw),
                "mimetype": source.mimetype,
                "res_model": self._name,
                "res_id": self.id,
                "description": BACKUP_MARK,
            })
            source.write({"raw": content})
            attachment = source
            body = _("The file %(file)s was replaced by the content of the online spreadsheet "
                     "(a copy of the previous file is kept on the spreadsheet).", file=source.name)
        else:
            if not record:
                raise UserError(_("This spreadsheet is not linked to a document: download it instead."))
            attachment = Attachment.create({
                "name": f"{self.name}_v{self.export_count + 2}.xlsx",
                "raw": content,
                "mimetype": xlsx.XLSX_MIMETYPES[0],
                "res_model": self.res_model,
                "res_id": self.res_id,
            })
            self.sudo().export_count += 1
            body = _("Exported from the online spreadsheet %(name)s.", name=self.name)
        if record and hasattr(record, "message_post"):
            record.message_post(body=body, attachment_ids=[attachment.id] if mode != "replace" else [])
        return {"id": attachment.id, "name": attachment.name}
