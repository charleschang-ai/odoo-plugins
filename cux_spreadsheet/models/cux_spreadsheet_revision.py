from odoo import fields, models


class CuxSpreadsheetRevision(models.Model):
    """A change of a spreadsheet made since its last snapshot, as sent by the
    editor that made it (o-spreadsheet revision message). Replayed by the
    editors that open the spreadsheet; removed by the next snapshot."""

    _name = "cux.spreadsheet.revision"
    _description = "Online Spreadsheet Change"
    _order = "id"

    spreadsheet_id = fields.Many2one("cux.spreadsheet", required=True, ondelete="cascade", index=True)
    revision_uuid = fields.Char(required=True, index=True)
    parent_uuid = fields.Char(required=True)
    message = fields.Text(required=True)

    _unique_revision = models.Constraint(
        "UNIQUE(spreadsheet_id, revision_uuid)",
        "A change can only be kept once.",
    )
