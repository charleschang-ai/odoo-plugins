from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Let the columns of the remembered layouts that have no field be guessed
    again.

    A layout now tells a column the user ignored (false) from a column for
    which no field was found (null, guessed again at the next paste). The
    layouts stored before cannot tell them apart: a column of new products
    stayed ignored for good, so they all become guessed again.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    for layout in env["cux.paste.layout"].search([]):
        mapping = layout.mapping
        if isinstance(mapping, list) and False in mapping:
            layout.mapping = [fname or None for fname in mapping]
