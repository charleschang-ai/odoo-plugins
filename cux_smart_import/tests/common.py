"""Run sample files through Smart Import as the dialog does."""

import base64
from pathlib import Path

from odoo import fields

SAMPLES = Path(__file__).resolve().parent / "samples"

# the products every sample refers to: code -> (name, price, cost)
SAMPLE_PRODUCTS = {
    "FAS-M8-30": ("六角螺栓", 0.35, 0.18),
    "FAS-N-M8": ("六角螺母", 0.12, 0.05),
    "FAS-W-M8": ("平垫圈", 0.06, 0.02),
    "TL-HD-01": ("手电钻", 268.0, 150.0),
    "TL-SD-06": ("螺丝刀套装", 45.5, 22.0),
    "EL-CB-25": ("电缆", 3.2, 1.9),
    "PK-BOX-L": ("纸箱", 6.8, 3.1),
}
SAMPLE_PARTNERS = ["上海某某贸易有限公司", "华东五金有限公司", "Acme Industrial Supply Co., Ltd."]


def sample(name):
    return (SAMPLES / name).read_bytes()


class SmartImportFlow:
    """Mixin for test cases: the steps of the Smart Import dialog."""

    @classmethod
    def ensure_sample_data(cls):
        """The partners and products of the samples (found again when the
        database already has them: a QA copy)."""
        Partner = cls.env["res.partner"]
        # the documents printed by Odoo (o1 to o4) name our company "Company1"
        cls.env.company.sudo().name = "Company1"
        cls.sample_partners = {}
        for name in SAMPLE_PARTNERS:
            partner = Partner.search([("name", "=", name)], limit=1) or Partner.create(
                {"name": name, "is_company": True}
            )
            cls.sample_partners[name] = partner
        Product = cls.env["product.template"].with_context(active_test=False)
        cls.sample_products = {}
        for code, (name, price, cost) in SAMPLE_PRODUCTS.items():
            product = Product.search([("default_code", "=", code)], limit=1)
            if not product:
                product = Product.create({
                    "name": name, "default_code": code, "list_price": price, "standard_price": cost,
                    "sale_ok": True, "purchase_ok": True,
                })
            product.active = True
            cls.sample_products[code] = product

    def run_file(self, model, filename, partner_id=None, mode="create", key_field=False, content=None,
                 picture_override=None, new_partner=None):
        """Parse, analyze, resolve and import a sample file.

        :param partner_id: for a document, the partner chosen by hand when the
            file does not give a known one
        :return: dict with ``parsed``, ``sheet``, ``mapping``, ``header``,
            ``document``, ``items``, ``result`` and ``job``
        """
        Engine = self.env["cux.smart.import.engine"]
        target = Engine.get_target(model)
        content = sample(filename) if content is None else content
        parsed = Engine.parse(model, filename, base64.b64encode(content).decode())
        sheet_index = parsed["default_sheet"]
        sheet = parsed["sheets"][sheet_index]
        header_row = sheet["header_row"]
        header = sheet["rows"][header_row] if header_row >= 0 else None
        data = sheet["rows"][header_row + 1:] if header_row >= 0 else sheet["rows"]
        document = sheet.get("document") or {}
        found_partner = (document.get("partner") or {}).get("partner_id") or False
        partner = partner_id or found_partner
        # as the dialog: the columns holding pictures of the data rows
        picture_cols = sorted({
            int(col) for row, image in (sheet.get("images") or {}).items()
            if int(row) > header_row for col in (image.get("cols") or {})
        })
        analysis = Engine.analyze(model, ([header] if header else []) + data, bool(header), partner,
                                  picture_cols=picture_cols)
        picture_mapping = {col: target for col, target in analysis["picture_mapping"].items() if target}
        if picture_override is not None:
            picture_mapping = picture_override
        mapping = analysis["mapping"]
        # as the dialog: with the matching rules of Smart Import
        Paste = self.env["cux.paste.engine"].with_context(
            cux_smart_import=True, cux_date_order=sheet.get("date_order"))
        resolved = Paste.resolve(target["row_model"], data, mapping, partner_id=partner)
        header_width = sum(1 for cell in header if cell.strip()) if header else 0
        items = []
        for index, row in enumerate(resolved["rows"]):
            if row["status"] not in ("ok", "warning"):
                continue
            filled = [cell for cell in data[index] if cell.strip()]
            if (header and data[index] == header) or (header_width >= 3 and len(filled) == 1):
                continue  # repeated header, note: skipped by default in the dialog
            values = {mapping[int(col)]: cell["value"] for col, cell in row["cells"].items()
                      if cell["value"] is not None}
            items.append({"row": header_row + 1 + index, "values": values})
        if target["document"]:
            price_col = mapping.index("price_unit") if "price_unit" in mapping else None
            result = Engine.import_document(parsed["job_id"], sheet_index, header_row, {
                "partner_id": False if new_partner else partner,
                # as the dialog when "New customer" is chosen
                "new_partner": new_partner or False,
                "partner_text": (document.get("partner") or {}).get("text") or "",
                "values": document.get("values") or {},
                # as the dialog: the key fields as found, record ids included
                "fields": {item["role"]: item["value"] for item in document.get("fields") or []},
                "field_extras": {k: v for item in document.get("fields") or [] for k, v in (item.get("extra") or {}).items()},
                "extra": [{"name": item["name"], "value": item["value"]} for item in document.get("extra") or []],
                "note": document.get("note") or "",
                "total": document.get("total"),
                "price_title": header[price_col] if header and price_col is not None else "",
            }, items, {"sheet_name": sheet["name"]})
        else:
            result = Engine.import_rows(parsed["job_id"], sheet_index, header_row, items, {
                "mode": mode, "key_field": key_field, "sheet_name": sheet["name"],
                "picture_mapping": picture_mapping,
            })
        return {
            "parsed": parsed,
            "sheet": sheet,
            "header": header,
            "mapping": mapping,
            "picture_mapping": analysis["picture_mapping"],
            "document": document,
            "items": items,
            "result": result,
            "job": self.env["cux.smart.import.job"].browse(parsed["job_id"]),
        }

    def system_languages(self):
        """The languages to run a file in, as the language of the user: the
        same file must be read the same way whatever that language."""
        codes = [code for code, _name in self.env["res.lang"].get_installed() if code in ("en_US", "zh_CN")]
        return codes or [self.env.lang or "en_US"]

    def use_language(self, lang):
        self.env = self.env(context=dict(self.env.context, lang=lang))

    def key_fields(self, run):
        return {item["role"]: item for item in run["document"]["fields"]}

    def local_day(self, record, fname):
        """``YYYY-MM-DD`` of a datetime field as its user sees it (in the
        time zone of the user, not in UTC)."""
        return fields.Datetime.context_timestamp(record, record[fname]).date().isoformat()

    def mapped(self, run, title):
        """Field of the column titled ``title``."""
        return run["mapping"][run["header"].index(title)]
