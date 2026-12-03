from odoo import api, fields, models
from odoo.exceptions import AccessError

from .paste_parsers import norm_alias


def rebuild_keys(cr, table, text_column, key_column, normalize):
    """Recompute the comparison keys of learned texts after the way texts are
    compared changed, merging the rows that now have the same key.

    "辦公椅" and "办公椅" were two keys, they are one now: the most recently
    used row is kept, with the uses of the others, and the others are deleted
    (two rows with the same key would break the unique index).
    """
    cr.execute(f"""
        SELECT id, res_model, COALESCE(partner_id, 0), {text_column}, use_count
          FROM {table}
         ORDER BY last_used DESC NULLS LAST, id DESC
    """)
    kept, merged = {}, []
    for row_id, res_model, partner_id, text, use_count in cr.fetchall():
        key = (res_model, partner_id, normalize(text or ""))
        if key in kept:
            kept[key][1] += use_count or 0
            merged.append(row_id)
        else:
            kept[key] = [row_id, use_count or 0]
    if merged:
        cr.execute(f"DELETE FROM {table} WHERE id IN %s", [tuple(merged)])
    # no unique key is met twice while the keys are rewritten one by one
    cr.execute(f"UPDATE {table} SET {key_column} = NULL")
    for (_model, _partner, key), (row_id, use_count) in kept.items():
        cr.execute(
            f"UPDATE {table} SET {key_column} = %s, use_count = %s WHERE id = %s",
            [key or None, use_count, row_id],
        )
    return len(merged)


class CuxPasteAlias(models.Model):
    """What a pasted text refers to, as chosen by a user.

    When a pasted product (or unit, tax, ...) name cannot be matched, or
    matches several records, the user picks the right record in the paste
    dialog. The choice is remembered here, per customer/vendor when the paste
    happens on a document that has one, so the same text matches directly
    the next time.
    """

    _name = "cux.paste.alias"
    _description = "Paste from Excel: Learned Name"
    _order = "last_used desc, id desc"

    name = fields.Char("Pasted Text", required=True)
    name_norm = fields.Char(compute="_compute_name_norm", store=True, index=True)
    res_model = fields.Char("Model", required=True, index=True)
    res_id = fields.Many2oneReference("Record ID", model_field="res_model", required=True)
    record_display = fields.Char("Matches", compute="_compute_record_display")
    partner_id = fields.Many2one(
        "res.partner", "Customer / Vendor", index=True, ondelete="cascade",
        help="Empty means the name is used for every partner.",
    )
    use_count = fields.Integer("Times Used", default=1)
    last_used = fields.Datetime(default=fields.Datetime.now)

    _name_uniq = models.UniqueIndex(
        "(res_model, COALESCE(partner_id, 0), name_norm)",
        "This name is already remembered for this partner.",
    )

    @api.depends("name")
    def _compute_name_norm(self):
        for alias in self:
            alias.name_norm = norm_alias(alias.name)

    @api.depends("res_model", "res_id")
    def _compute_record_display(self):
        for alias in self:
            record = alias._cux_target()
            if not record:
                alias.record_display = False
            elif record.has_access("read"):
                alias.record_display = record.display_name
            else:
                # never the name of a record the user may not read
                alias.record_display = f"{alias.res_model},{alias.res_id}"

    def _cux_target(self):
        """Return the target record, or an empty recordset when it is gone."""
        self.ensure_one()
        if not self.res_model or self.res_model not in self.env or not self.res_id:
            return None
        record = self.env[self.res_model].browse(self.res_id).exists()
        return record or None

    @api.model
    def _cux_lookup(self, res_model, text, partner):
        """Return the record a pasted text was mapped to, if still usable."""
        key = norm_alias(text)
        if not key:
            return None
        domain = [("res_model", "=", res_model), ("name_norm", "=", key)]
        aliases = self.browse()
        if partner:
            aliases = self.search(domain + [("partner_id", "=", partner.id)], limit=1)
        if not aliases:
            aliases = self.search(domain + [("partner_id", "=", False)], limit=1)
        if not aliases:
            return None
        record = aliases._cux_target()
        if not record:
            return None
        if "active" in record._fields and not record.active:
            return None
        try:
            record.check_access("read")
        except AccessError:
            return None
        return record

    @api.model
    def _cux_remember(self, res_model, text, res_id, partner):
        key = norm_alias(text)
        if not key or not res_id:
            return self.browse()
        alias = self.search([
            ("res_model", "=", res_model),
            ("name_norm", "=", key),
            ("partner_id", "=", partner.id if partner else False),
        ], limit=1)
        if alias:
            alias.write({
                "res_id": res_id,
                "use_count": alias.use_count + 1,
                "last_used": fields.Datetime.now(),
            })
            return alias
        return self.create({
            "name": text.strip(),
            "res_model": res_model,
            "res_id": res_id,
            "partner_id": partner.id if partner else False,
        })
