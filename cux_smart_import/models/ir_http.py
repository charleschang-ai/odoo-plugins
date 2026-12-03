from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        result = super().session_info()
        if self.env.user._is_internal():
            result["cux_smart_import_models"] = self.env["cux.smart.import.engine"]._cux_models()
        return result
