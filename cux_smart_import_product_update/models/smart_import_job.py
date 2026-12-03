from odoo import fields, models


class CuxSmartImportJob(models.Model):
    _inherit = "cux.smart.import.job"

    mode = fields.Selection(
        selection_add=[("update", "Update Existing Only")],
        ondelete={"update": "set default"},
    )
