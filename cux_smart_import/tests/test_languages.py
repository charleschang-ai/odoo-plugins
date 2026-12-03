from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestLanguages(TransactionCase):
    """A database set up in Chinese only: English is not an installed
    language, the English names of a file are still found."""

    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("zh_CN")
        Lang = self.env.registry["res.lang"]
        get_installed = Lang.get_installed
        self.patch(Lang, "get_installed", lambda lang: [l for l in get_installed(lang) if l[0] != "en_US"])

    def _translate(self, record, english, chinese):
        # in SQL: writing the Chinese name while English is not installed
        # would also overwrite the English one
        self.env.cr.execute(
            f'UPDATE "{record._table}" SET name = jsonb_build_object(%s, %s, %s, %s) WHERE id = %s',
            ["en_US", english, "zh_CN", chinese, record.id],
        )
        record.invalidate_recordset(["name"])

    def test_country_named_in_english(self):
        singapore = self.env.ref("base.sg")
        self._translate(singapore, "Singapore", "新加坡")
        engine = self.env["cux.smart.import.engine"].with_context(lang="zh_CN")
        self.assertEqual(engine._cux_country("Singapore"), singapore)
        self.assertEqual(engine._cux_country("新加坡"), singapore)

    def test_unit_named_in_english(self):
        units = self.env.ref("uom.product_uom_unit")
        self._translate(units, "Paste Units", "件")
        paste = self.env["cux.paste.engine"].with_context(lang="zh_CN")
        self.assertEqual(paste._cux_unit_named("Paste Units"), units)
        self.assertEqual(paste._cux_unit_named("件"), units)
