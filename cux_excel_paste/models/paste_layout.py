from odoo import api, fields, models


class CuxPasteLayout(models.Model):
    """A column layout confirmed by a user when pasting.

    Keyed by the pasted header row (``h:...``) or, for pastes without a header,
    by the shape of the columns (``s:...``: one letter per column, n=number,
    d=date, t=text, e=empty). The next paste with the same key, into the same
    list and for the same customer/vendor, gets the same column mapping.
    """

    _name = "cux.paste.layout"
    _description = "Paste from Excel: Remembered Column Layout"
    _order = "last_used desc, id desc"
    _rec_name = "header_preview"

    res_model = fields.Char("Model", required=True, index=True)
    context_key = fields.Char(
        "Pasted Into", required=True, index=True,
        help="The list the rows were pasted into: '<parent model>.<field>' for the lines "
             "of a document, 'list' for a list view.",
    )
    partner_id = fields.Many2one(
        "res.partner", "Customer / Vendor", index=True, ondelete="cascade",
        help="Layouts are remembered per commercial partner of the document; empty means "
             "the layout applies to any partner.",
    )
    signature = fields.Char(required=True, index=True)
    has_header = fields.Boolean("First Row Is a Header")
    header_preview = fields.Char("Columns")
    mapping = fields.Json(help="Field name for each pasted column: false when the user "
                               "ignored it, null when no field was found for it (guessed again).")
    mapping_display = fields.Char("Mapped To", compute="_compute_mapping_display")
    use_count = fields.Integer("Times Used", default=1)
    last_used = fields.Datetime(default=fields.Datetime.now)

    _signature_uniq = models.UniqueIndex(
        "(res_model, context_key, COALESCE(partner_id, 0), signature)",
        "This column layout is already remembered.",
    )

    @api.depends("res_model", "mapping")
    def _compute_mapping_display(self):
        for layout in self:
            model = self.env[layout.res_model] if layout.res_model in self.env else None
            labels = []
            for fname in layout.mapping or []:
                if not fname:
                    labels.append("-")
                elif model is not None and fname in model._fields:
                    labels.append(model._fields[fname]._description_string(self.env))
                else:
                    labels.append(fname)
            layout.mapping_display = " | ".join(labels)

    @api.model
    def _cux_find(self, res_model, context_key, partner, signature):
        domain = [
            ("res_model", "=", res_model),
            ("context_key", "=", context_key or "list"),
            ("signature", "=", signature),
        ]
        if partner:
            layout = self.search(domain + [("partner_id", "=", partner.id)], limit=1)
            if layout:
                return layout
        if signature.startswith("s:") and partner:
            # a column shape alone is too weak to be shared across partners
            return self.browse()
        return self.search(domain + [("partner_id", "=", False)], limit=1)

    @api.model
    def _cux_remember(self, res_model, context_key, partner, signature, mapping,
                      has_header, header_preview):
        domain = [
            ("res_model", "=", res_model),
            ("context_key", "=", context_key or "list"),
            ("signature", "=", signature),
            ("partner_id", "=", partner.id if partner else False),
        ]
        layout = self.search(domain, limit=1)
        values = {
            "mapping": mapping,
            "has_header": has_header,
            "header_preview": (header_preview or "")[:250],
            "last_used": fields.Datetime.now(),
        }
        if layout:
            values["use_count"] = layout.use_count + 1
            layout.write(values)
            return layout
        return self.create({
            **values,
            "res_model": res_model,
            "context_key": context_key or "list",
            "signature": signature,
            "partner_id": partner.id if partner else False,
        })
