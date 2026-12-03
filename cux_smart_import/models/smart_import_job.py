import psycopg2

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import mute_logger


class CuxSmartImportJob(models.Model):
    """One imported file: what it created and updated, and its errors."""

    _name = "cux.smart.import.job"
    _description = "Smart Import Job"
    _order = "id desc"

    name = fields.Char("File", required=True)
    res_model = fields.Char("Model", required=True, index=True)
    res_model_name = fields.Char("Imported As", compute="_compute_res_model_name")
    attachment_id = fields.Many2one("ir.attachment", "Imported File", readonly=True, ondelete="set null")
    state = fields.Selection(
        [("draft", "Not Imported"), ("done", "Imported"), ("undone", "Undone")],
        default="draft", required=True, readonly=True,
    )
    sheet_name = fields.Char("Sheet", readonly=True)
    header_row = fields.Integer("Header Row", readonly=True, help="Row of the column titles, from 1; 0 when the file has none.")
    mode = fields.Selection(
        [("create", "Create Only"), ("upsert", "Update Existing, Create Others")],
        default="create", readonly=True,
    )
    key_field = fields.Char("Matched On", readonly=True)
    created_ids = fields.Json("Created Record IDs", readonly=True, default=list)
    updated_ids = fields.Json("Updated Record IDs", readonly=True, default=list)
    created_partner_id = fields.Many2one(
        "res.partner", "Created Partner", readonly=True, ondelete="set null",
        help="The customer or vendor created with the document: deleted too when the import is undone.",
    )
    created_count = fields.Integer("Created", readonly=True)
    updated_count = fields.Integer("Updated", readonly=True)
    error_count = fields.Integer("Errors", readonly=True)
    image_count = fields.Integer("Pictures", readonly=True)
    log = fields.Text("Messages", readonly=True)
    user_id = fields.Many2one("res.users", "Imported By", default=lambda self: self.env.user, readonly=True, index=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, readonly=True)

    @api.depends("res_model")
    def _compute_res_model_name(self):
        names = {
            model.model: model.name
            for model in self.env["ir.model"].sudo().search([
                ("model", "in", list(set(self.mapped("res_model"))))
            ])
        }
        for job in self:
            job.res_model_name = names.get(job.res_model, job.res_model)

    @api.autovacuum
    def _gc_draft_jobs(self):
        """Files uploaded but never imported are kept one day, then deleted
        with their attachment."""
        limit = fields.Datetime.subtract(fields.Datetime.now(), days=1)
        self.sudo().search([("state", "=", "draft"), ("create_date", "<", limit)]).unlink()

    def _cux_add_log(self, messages):
        if not messages:
            return
        self.ensure_one()
        self.log = "\n".join(filter(None, [self.log or "", *messages]))

    def _cux_records(self, ids):
        self.ensure_one()
        if self.res_model not in self.env:
            return None
        return self.env[self.res_model].browse(ids or []).exists()

    def action_open_records(self):
        self.ensure_one()
        records = self._cux_records((self.created_ids or []) + (self.updated_ids or []))
        if records is None:
            raise UserError(self.env._("The model %s is not installed anymore.", self.res_model))
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Imported: %s", self.name),
            "res_model": self.res_model,
            "view_mode": "list,form",
            "views": [(False, "list"), (False, "form")],
            "domain": [("id", "in", records.ids)],
            "context": {"active_test": False},
        }

    def action_undo(self):
        """Delete the records created by the import.

        Updated records keep their new values: an update can't be undone.
        Records already used elsewhere (a product on a sales order) can't be
        deleted: they are listed in the messages and kept.
        """
        for job in self:
            if job.state != "done":
                raise UserError(self.env._("Only an imported file can be undone."))
            records = job._cux_records(job.created_ids)
            if records is None:
                raise UserError(self.env._("The model %s is not installed anymore.", job.res_model))
            records.check_access("unlink")
            kept, messages = [], []
            try:
                with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                    records.unlink()
                    self.env.flush_all()
            except (UserError, ValidationError, AccessError, psycopg2.Error):
                for record in records:
                    try:
                        with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                            record.unlink()
                            self.env.flush_all()
                    except (UserError, ValidationError, AccessError, psycopg2.Error) as e:
                        kept.append(record.id)
                        messages.append(self.env._(
                            "%(record)s is kept: %(error)s",
                            record=record.display_name, error=getattr(e, "args", [str(e)])[0],
                        ))
            partner = job.created_partner_id
            if partner and not kept:
                # the customer or vendor created with the document, unless it
                # is used since (another order, an invoice...)
                try:
                    with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                        partner.unlink()
                        self.env.flush_all()
                except (UserError, ValidationError, AccessError, psycopg2.Error) as e:
                    messages.append(self.env._(
                        "%(record)s is kept: %(error)s",
                        record=partner.display_name, error=getattr(e, "args", [str(e)])[0],
                    ))
            job.write({
                "state": "undone",
                "created_ids": kept,
                "created_count": len(kept),
            })
            job._cux_add_log([self.env._("Undone by %s.", self.env.user.name), *messages])
        return True
