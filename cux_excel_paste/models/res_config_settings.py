from odoo import api, fields, models

LIST_MODELS_PARAM = "cux_excel_paste.list_models"
DEFAULT_LIST_MODELS = "product.template,product.product,res.partner"


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    cux_paste_list_model_ids = fields.Many2many(
        "ir.model",
        string="Paste from Excel in List Views",
        compute="_compute_cux_paste_list_model_ids",
        inverse="_inverse_cux_paste_list_model_ids",
        help="Pasting rows into the list view of these models creates the records directly. "
             "Pasting into the lines of a document (sales order, invoice, ...) is always "
             "available, and only adds lines to the unsaved document.",
    )

    @api.model
    def _cux_paste_list_models(self):
        value = self.env["ir.config_parameter"].sudo().get_str(LIST_MODELS_PARAM, DEFAULT_LIST_MODELS)
        return [name.strip() for name in (value or "").split(",") if name.strip()]

    def _compute_cux_paste_list_model_ids(self):
        models_ = self.env["ir.model"].search([("model", "in", self._cux_paste_list_models())])
        for settings in self:
            settings.cux_paste_list_model_ids = models_

    def _inverse_cux_paste_list_model_ids(self):
        for settings in self:
            self.env["ir.config_parameter"].sudo().set_str(
                LIST_MODELS_PARAM, ",".join(settings.cux_paste_list_model_ids.mapped("model"))
            )
