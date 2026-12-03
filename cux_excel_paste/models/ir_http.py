from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        result = super().session_info()
        if self.env.user._is_internal():
            result["cux_paste_list_models"] = self.env["res.config.settings"]._cux_paste_list_models()
        return result
