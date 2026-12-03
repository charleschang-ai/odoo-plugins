from odoo.addons.cux_excel_paste.models.paste_alias import rebuild_keys
from odoo.addons.cux_excel_paste.models.paste_parsers import norm_alias, norm_header


def migrate(cr, version):
    """Recompute the stored keys of what was learned.

    Pasted names and column titles are now compared whatever the script they
    are written in (Traditional Chinese, Japanese kanji, accents): the keys
    stored with the previous version would no longer be found, and names that
    were learned once per spelling ("辦公椅", "办公椅") are merged.
    """
    rebuild_keys(cr, "cux_paste_alias", "name", "name_norm", norm_alias)
    rebuild_keys(cr, "cux_paste_header", "header", "header_norm", norm_header)
