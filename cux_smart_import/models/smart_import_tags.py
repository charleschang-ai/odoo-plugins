import psycopg2

from odoo import api, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import clean_context, mute_logger

from odoo.addons.cux_excel_paste.models import paste_parsers as pp

from .smart_import_engine import error_message


class CuxSmartImportEngine(models.AbstractModel):
    _inherit = "cux.smart.import.engine"

    @api.model
    def create_missing_tags(self, model, field_name, texts):
        """Create the records a column of tags names and that do not exist
        ("重点客户, 文具"): "Create them all" of a many2many column. Each
        cell may name several records; the ones found are left as they are.

        :return: ``{"created": {name: [id, display_name]}, "errors": {name: message}}``
        """
        Model = self.env[model]
        field = Model._fields.get(field_name)
        if not field or field.type != "many2many":
            raise UserError(self.env._("Records can only be created for a column of tags."))
        Paste = self._cux_paste()
        # without the defaults of the action of the list
        Comodel = self.env[field.comodel_name].with_context(clean_context(self.env.context))
        if Paste._cux_creatable(Comodel) != "quick":
            raise UserError(self.env._(
                "A %s cannot be created from its name alone: create it from its form.", Comodel._description,
            ))
        created, errors = {}, {}
        names = dict.fromkeys(pp.squash(name) for text in texts or [] for name in pp.split_many(text))
        for name in names:
            if not name:
                continue
            _match, record, _candidates = Paste._cux_match_record(Comodel._name, name, None)
            if record:
                continue  # found: as when the cell is read
            try:
                with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                    created[name] = list(Comodel.name_create(name))
            except (UserError, ValidationError, AccessError, ValueError, psycopg2.Error) as e:
                errors[name] = error_message(e)
        return {"created": created, "errors": errors}
