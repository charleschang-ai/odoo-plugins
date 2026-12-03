import re
import unicodedata

from odoo import api, models

PRODUCT_MODELS = ("product.template", "product.product")
# a product is found with its internal reference and its name together
NAME_CODE_KEY = "default_code,name"
_SPACES_RE = re.compile(r"\s+")


def name_key(text):
    """A name as it is compared: full-width characters as half-width ones
    ("（计价单位：台）" is "(计价单位:台)"), without spaces, without case."""
    return _SPACES_RE.sub("", unicodedata.normalize("NFKC", str(text or ""))).casefold()


def code_key(text):
    return str(text or "").strip()


class CuxSmartImportEngine(models.AbstractModel):
    _inherit = "cux.smart.import.engine"

    @api.model
    def _cux_import_modes(self):
        # "update": the existing records only, nothing is created
        return [*super()._cux_import_modes(), "update"]

    @api.model
    def _cux_key_fields(self, model, handler):
        keys = super()._cux_key_fields(model, handler)
        if model in PRODUCT_MODELS:
            Model = self.env[model]
            label = "%s + %s" % (
                Model._fields["default_code"]._description_string(self.env),
                Model._fields["name"]._description_string(self.env),
            )
            keys.insert(0, {"name": NAME_CODE_KEY, "label": label})
        return keys

    def _cux_match_rows(self, Model, handler, key_field, rows):
        """With "Internal Reference + Name", a row updates the product that
        has both. A row that has one of them only is a conflict, never a new
        product: another product already has its internal reference, or its
        name."""
        if key_field != NAME_CODE_KEY or Model._name not in PRODUCT_MODELS:
            return super()._cux_match_rows(Model, handler, key_field, rows)
        pairs = [
            (code_key((item.get("values") or {}).get("default_code")),
             str((item.get("values") or {}).get("name") or "").strip())
            for item in rows
        ]
        codes = {code for code, name in pairs if code and name}
        names = {name for code, name in pairs if code and name}
        Search = Model.with_context(active_test=False)
        found = Model.browse()
        if codes:
            found |= Search.search([("default_code", "in", list(codes))])
        if names:
            found |= Search.search([("name", "in", list(names))])
        by_code, by_name = {}, {}
        for record in found:
            if record.default_code:
                by_code[code_key(record.default_code)] = by_code.get(code_key(record.default_code), Model.browse()) | record
            by_name[name_key(record.name)] = by_name.get(name_key(record.name), Model.browse()) | record

        result = []
        for code, name in pairs:
            if not code or not name:
                # no key: a new product in "upsert", an error in "update"
                result.append((Model.browse(), None))
                continue
            same_code = by_code.get(code, Model.browse())
            same = same_code.filtered(lambda record: name_key(record.name) == name_key(name))
            if same:
                result.append((same, None))
            elif same_code:
                result.append((Model.browse(), self.env._(
                    "The internal reference “%(code)s” is the one of “%(product)s”, whose name is "
                    "different: the row is not imported.",
                    code=code, product=same_code[0].name,
                )))
            elif other := by_name.get(name_key(name)):
                if other[0].default_code:
                    message = self.env._(
                        "A product has the same name with the internal reference “%s”: the row is "
                        "not imported.", other[0].default_code,
                    )
                else:
                    message = self.env._(
                        "A product has the same name and no internal reference: the row is not imported.",
                    )
                result.append((Model.browse(), message))
            else:
                result.append((Model.browse(), None))
        return result

    def _cux_update_values(self, Model, key_field, values):
        """The internal reference and the name found the product: they stay
        as they are written on it."""
        values = super()._cux_update_values(Model, key_field, values)
        if key_field == NAME_CODE_KEY and Model._name in PRODUCT_MODELS:
            values = {fname: value for fname, value in values.items() if fname not in ("default_code", "name")}
        return values
