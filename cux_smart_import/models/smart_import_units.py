import re

from odoo import api, models
from odoo.tools import clean_context

# "预计金额（万元）", "金额/万元", "Revenue (k USD)": the numbers of the column
# are in ten thousands, thousands... The unit is added to each number of the
# column ("12" becomes "12万"), which the number parser reads as 120000, and
# which the user sees in the preview.
_TITLE_UNIT_RE = re.compile(
    r"(?:[(（\[【]\s*|/\s*|单位\s*[:：]\s*|單位\s*[:：]\s*)"
    r"(百万|百萬|万|萬|亿|億|千|k)\s*"
    r"(?:元|美元|港元|港币|港幣|欧元|歐元|人民币|人民幣|台币|台幣|rmb|cny|usd|eur|hkd|twd|\$|¥|￥)?"
    r"\s*(?:[)）\]】]|$)",
    re.IGNORECASE,
)
_PLAIN_NUMBER_RE = re.compile(r"^-?\d[\d,]*(?:\.\d+)?$")


class CuxSmartImportEngine(models.AbstractModel):
    _inherit = "cux.smart.import.engine"

    @api.model
    def parse(self, model, filename, data):
        # the import job and its file are created without the defaults of the
        # action of the list ("default_type": "opportunity" of the pipeline is
        # no type of an attachment)
        self = self.with_context(clean_context(self.env.context))
        result = super(CuxSmartImportEngine, self).parse(model, filename, data)
        for sheet in result.get("sheets") or []:
            sheet["rows"] = self._cux_title_units(sheet["rows"], sheet.get("header_row", -1))
        return result

    def _cux_title_units(self, rows, header_row):
        """Write the unit of the column title on the plain numbers below it."""
        if header_row is None or header_row < 0 or header_row >= len(rows):
            return rows
        units = {}
        for col, title in enumerate(rows[header_row]):
            match = _TITLE_UNIT_RE.search(title or "")
            if match:
                unit = match.group(1)
                units[col] = "k" if unit.lower() == "k" else unit
        if not units:
            return rows
        result = list(rows[:header_row + 1])
        for row in rows[header_row + 1:]:
            row = list(row)
            for col, unit in units.items():
                if col < len(row) and _PLAIN_NUMBER_RE.match((row[col] or "").strip()):
                    row[col] = row[col].strip() + unit
            result.append(row)
        return result
