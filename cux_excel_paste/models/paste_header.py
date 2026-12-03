from odoo import api, fields, models

from .paste_parsers import norm_header


class CuxPasteHeader(models.Model):
    """What a column title means, as corrected by a user.

    When a user changes the field of a pasted column (or ignores a column
    that was mapped), the title of that column is remembered with the chosen
    field. Unlike a remembered layout, which needs the same whole header row,
    a learned title is used wherever it appears: the next spreadsheet with a
    column called the same way is mapped right, whatever its other columns.
    """

    _name = "cux.paste.header"
    _description = "Paste from Excel: Learned Column Title"
    _order = "last_used desc, id desc"
    _rec_name = "header"

    res_model = fields.Char("Model", required=True, index=True)
    header = fields.Char("Column Title", required=True)
    header_norm = fields.Char(compute="_compute_header_norm", store=True, index=True)
    field_name = fields.Char("Field", help="Technical name of the field; empty to ignore the column.")
    field_label = fields.Char("Mapped To", compute="_compute_field_label")
    partner_id = fields.Many2one(
        "res.partner", "Customer / Vendor", index=True, ondelete="cascade",
        help="Empty means the title is understood this way for every partner.",
    )
    use_count = fields.Integer("Times Used", default=1)
    last_used = fields.Datetime(default=fields.Datetime.now)

    _header_uniq = models.UniqueIndex(
        "(res_model, COALESCE(partner_id, 0), header_norm)",
        "This column title is already learned for this partner.",
    )

    @api.depends("header")
    def _compute_header_norm(self):
        for record in self:
            record.header_norm = norm_header(record.header)

    @api.depends("res_model", "field_name")
    def _compute_field_label(self):
        for record in self:
            model = self.env[record.res_model] if record.res_model in self.env else None
            field = model._fields.get(record.field_name) if model is not None else None
            if not record.field_name:
                record.field_label = self.env._("(ignored)")
            elif field:
                record.field_label = field._description_string(self.env)
            else:
                record.field_label = record.field_name

    @api.model
    def _cux_lookup_many(self, res_model, keys, partner):
        """Return ``{normalized title: field name or False (ignore)}``.

        A title learned for the partner of the document wins over the one
        learned for every partner.
        """
        keys = [key for key in set(keys) if key]
        if not keys:
            return {}
        domain = [("res_model", "=", res_model), ("header_norm", "in", keys)]
        partner_id = partner.id if partner else False
        records = self.search(domain + [("partner_id", "in", [partner_id, False])])
        result = {}
        # the titles learned for everyone first, then the partner's own on top
        for record in records.sorted(lambda r: bool(r.partner_id)):
            result[record.header_norm] = record.field_name or False
        return result

    @api.model
    def _cux_remember(self, res_model, header, field_name, partner, for_everyone=True):
        key = norm_header(header)
        if not key:
            return
        if not partner:
            partner_ids = [False]
        else:
            partner_ids = [partner.id, False] if for_everyone else [partner.id]
        for partner_id in partner_ids:
            record = self.search([
                ("res_model", "=", res_model),
                ("header_norm", "=", key),
                ("partner_id", "=", partner_id),
            ], limit=1)
            if not record:
                self.create({
                    "res_model": res_model,
                    "header": header.strip(),
                    "field_name": field_name or False,
                    "partner_id": partner_id,
                })
            elif (record.field_name or False) == (field_name or False):
                record.write({"use_count": record.use_count + 1, "last_used": fields.Datetime.now()})
            elif partner_id or not partner:
                # the meaning for everyone only changes from a paste without
                # partner: one customer's wording must not undo the others'
                record.write({
                    "field_name": field_name or False,
                    "use_count": 1,
                    "last_used": fields.Datetime.now(),
                })
