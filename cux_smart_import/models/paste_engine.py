from odoo import api, models
from odoo.exceptions import AccessError

from odoo.addons.cux_excel_paste.models import paste_parsers as pp

from ..tools.chinese import has_traditional, to_simplified
from ..tools.languages import name_languages

# Words used for units in customers' and vendors' files, by unit record.
# Counting words (个, 台, 套...) all mean "Units": what matters is the
# quantity, the product keeps its own unit when it has another one.
UNIT_WORDS = {
    "uom.product_uom_unit": """个 件 只 台 套 把 支 根 条 张 块 片 粒 颗 枚 副 双 组 部 辆 本 卷 头 盏 樘
        pcs pc ea each unit units piece pieces set sets nos no""",
    "uom.product_uom_dozen": "打 dozen dozens doz dz",
    "uom.product_uom_meter": "米 m meter meters metre metres",
    "uom.product_uom_cm": "厘米 公分 cm",
    "uom.product_uom_millimeter": "毫米 mm",
    "uom.product_uom_km": "千米 公里 km",
    "uom.product_uom_square_meter": "平方米 平米 ㎡ m2 m² sqm",
    "uom.product_uom_cubic_meter": "立方米 方 m3 m³ cbm",
    "uom.product_uom_kgm": "千克 公斤 kg kgs kilo kilogram kilograms",
    "uom.product_uom_gram": "克 g gram grams",
    "uom.product_uom_ton": "吨 t ton tons tonne tonnes",
    "uom.product_uom_litre": "升 公升 l litre litres liter liters",
    "uom.product_uom_milliliter": "毫升 ml",
    "uom.product_uom_hour": "小时 h hr hrs hour hours",
    "uom.product_uom_day": "天 日 day days",
}
UNIT_WORDS = {xmlid: set(words.split()) for xmlid, words in UNIT_WORDS.items()}

# Packaging units: a box, a carton, a bottle hold a number of pieces that
# depends on the product. They are never taken for "Units": only a unit of
# that very name is used, otherwise the cell is left unmatched so that the
# unit can be created (with its number of pieces) from the dialog.
PACKAGE_WORDS = set("""盒 箱 包 袋 桶 瓶 罐 筐 篓 托 托盘 扎 捆 听 提 板 件箱 纸箱 外箱 内盒
    box boxes bx carton cartons ctn ctns case cases pack packs pk pkg bag bags bottle bottles btl
    can cans drum drums barrel barrels pail pallet pallets plt bundle bundles""".split())

# Smart Import sets this context key on its calls: the rules below do not
# change the "Paste from Excel" dialog of cux_excel_paste.
CONTEXT_FLAG = "cux_smart_import"


class CuxPasteEngine(models.AbstractModel):
    """Matching improvements for the files of customers and vendors.

    * units: the usual Chinese and English unit words ("个", "台", "米",
      "pcs", "kg") find the standard units, whatever their names in the
      database;
    * packaging units ("盒", "箱", "box"): only a unit of that name, never
      "Units";
    * translated names (categories, units, taxes): a name written in another
      installed language than the user's is found too.

    Only for the calls of Smart Import (context key ``cux_smart_import``).
    """

    _inherit = "cux.paste.engine"

    @api.model
    def resolve(self, model, rows, mapping, partner_id=False):
        """Dates written with numbers only ("12/10/2026") are read in the
        order of the file (context ``cux_date_order``, found when the file is
        read), not in the date format of the user: an English file is read
        the same way on a database in Chinese, and the other way round."""
        if self.env.context.get(CONTEXT_FLAG) and model in self.env:
            Model = self.env[model]
            Engine = self.env["cux.smart.import.engine"]
            date_cols = [
                col for col, fname in enumerate(mapping)
                if fname and fname in Model._fields and Model._fields[fname].type in ("date", "datetime")
            ]
            if date_cols:
                fixed = []
                for row in rows:
                    row = list(row)
                    for col in date_cols:
                        if col < len(row) and isinstance(row[col], str):
                            row[col] = Engine._cux_numeric_date(row[col]) or row[col]
                    fixed.append(row)
                rows = fixed
        return super().resolve(model, rows, mapping, partner_id=partner_id)

    def _cux_match_record(self, comodel_name, text, partner, quick=False, **kwargs):
        # **kwargs: the paste engine adds options (domain...) over time
        if not self.env.context.get(CONTEXT_FLAG) or comodel_name not in self.env:
            return super()._cux_match_record(comodel_name, text, partner, quick=quick, **kwargs)
        domain = kwargs.get("domain") or []
        if has_traditional(text):
            # "個", "螺絲刀套裝": the record may be named either way
            match, record, candidates = super()._cux_match_record(
                comodel_name, text, partner, quick=quick, **kwargs,
            )
            if match != "none":
                return match, record, candidates
            text = to_simplified(text)
        if comodel_name == "uom.uom" and pp.clean(text).lower() in PACKAGE_WORDS:
            unit = self._cux_unit_named(text, domain)
            return ("exact", unit, []) if unit else ("none", None, [])
        match, record, candidates = super()._cux_match_record(
            comodel_name, text, partner, quick=quick, **kwargs,
        )
        if match != "none":
            return match, record, candidates
        if comodel_name == "uom.uom":
            unit = self._cux_unit_from_word(text)
            if unit and (not domain or unit.filtered_domain(domain)):
                return "exact", unit, []
        found = self._cux_match_other_languages(comodel_name, text, domain)
        if found:
            return "exact", found, []
        return match, record, candidates

    @api.model
    def _cux_unit_named(self, text, domain=None):
        """The active unit whose name, in any installed language or English, is the text."""
        key = pp.clean(text).lower()
        Uom = self.env["uom.uom"]
        for code in name_languages(self.env):
            units = Uom.with_context(lang=code).search(domain or [])
            found = units.filtered(lambda u: pp.clean(u.name).lower() == key)
            if len(found) == 1:
                return found.with_context(lang=self.env.lang)
        return None

    @api.model
    def _cux_unit_from_word(self, text):
        key = pp.clean(text).lower()
        for xmlid, words in UNIT_WORDS.items():
            if key in words:
                unit = self.env.ref(xmlid, raise_if_not_found=False)
                if unit and unit.active:
                    return unit
        return None

    @api.model
    def _cux_match_other_languages(self, comodel_name, text, domain=None):
        Comodel = self.env[comodel_name]
        # the display name may be computed from a translated name (categories)
        names = {Comodel._rec_name or "name", "name"}
        if not any(Comodel._fields.get(fname) is not None and Comodel._fields[fname].translate for fname in names):
            return None
        key = pp.norm_alias(text)
        current = self.env.lang or "en_US"
        for code in name_languages(self.env):
            if code == current:
                continue
            try:
                found = Comodel.with_context(lang=code).name_search(text, domain=domain or None, limit=5)
            except (AccessError, ValueError):
                return None
            exact = [rid for rid, name in found if pp.norm_alias(name) == key]
            if len(exact) == 1:
                return Comodel.browse(exact[0])
        return None
