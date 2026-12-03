import base64
import logging
import re

import psycopg2

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import mute_logger
from odoo.tools.misc import get_lang
from odoo.tools.image import ImageProcess, image_process

from odoo.addons.cux_excel_paste.models import paste_parsers as pp

from ..tools import pictures, spreadsheet
from ..tools.chinese import to_simplified

_logger = logging.getLogger(__name__)

PASTE_ENGINE = "cux.paste.engine"
CONTEXT_KEY = "smart_import"
THUMB_SIZE = (64, 64)
MAX_THUMBS = 300
HEADER_SCAN = 15
_BRACKETS_RE = re.compile(r"[(（\[【][^)）\]】]*[)）\]】]")
_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_./]*$")
# "5.00 Units", "10箱", "2 pcs": a quantity and its unit in one cell
_QTY_UNIT_RE = re.compile(r"^(\d[\d,]*(?:\.\d+)?)\s*([^\d\s%$¥￥€£][^\d%]{0,11})$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
QTY_FIELDS = ("product_uom_qty", "product_qty", "quantity", "qty")
UOM_FIELDS = ("product_uom_id", "uom_id", "product_uom")

# a column of pictures that goes to the extra pictures of the record (the
# media of a product...), see _cux_attach_extra_images
EXTRA_PICTURES = "__extra__"
# titles that say "pictures" and nothing about which ones
PICTURE_WORDS = set("""图片 图 图像 照片 相片 产品图片 产品图 商品图片 商品图 主图 产品照片 实物图 样图 效果图
    image images picture pictures photo photos img pic pics productimage productpicture productphoto
    itemimage itempicture""".split())

# Column titles that are never imported: line numbers and computed amounts
IGNORED_HEADERS = """序号 行号 项次 项目序号 金额 小计 合计 总价 总金额 含税金额 不含税金额 价税合计 金额元
    no nr sn sno serialno line lineno linenumber amount lineamount total linetotal subtotal
    extendedprice extprice extendedamount extamount totalprice totalamount value netamount
    grossamount amountusd""".split()


def header_key(text):
    """Key of a column title: Simplified Chinese, no units in brackets, no
    spaces or punctuation ("單價(元)" and "单价" are "单价")."""
    text = to_simplified(text or "")
    return pp.norm_header(_BRACKETS_RE.sub("", text)) or pp.norm_header(text)


class CuxSmartImportEngine(models.AbstractModel):
    """Import a file into the records of a model, or into one document.

    The web client calls, in order:

    * ``get_target``: the fields a column can be mapped to;
    * ``parse``: read the file, keep it on a new import job, and return the
      rows of every sheet, the guessed header row, the pictures of the rows
      and, for documents, what was read above and below the table;
    * ``analyze``: the column matching of "Paste from Excel", completed with
      the synonyms of the handler; ``cux.paste.engine.resolve``: the
      conversion of the cells;
    * ``import_rows`` (records, by chunks) or ``import_document`` (one order
      and its lines); the job keeps what was done, for "Undo".

    Plugins declare what can be imported by extending :meth:`_cux_handlers`.
    """

    _name = "cux.smart.import.engine"
    _description = "Smart Import Engine"

    # ------------------------------------------------------------------
    # Handlers (extended by the plugins)
    # ------------------------------------------------------------------

    @api.model
    def _cux_handlers(self):
        """What can be imported, ``{model: handler}`` where handler is::

            {
                "candidates": [{"name": field, "visible": bool}],
                "key_fields": [field, ...],   # to update existing records
                "image_field": field or False,
                "synonyms": {field: ["column title", ...]},
                "name_field": field,          # required text field ("name")
                "code_field": field,          # internal reference, if any
                "document": {...},            # see smart_import_document
            }

        ``visible`` candidates are listed first in the column drop-downs. For
        a document (sales order...), the candidates and synonyms are those of
        its lines.
        """
        return {}

    @api.model
    def _cux_models(self):
        return [
            model for model in self._cux_handlers()
            if model in self.env and self.env[model].has_access("create")
        ]

    @api.model
    def _cux_handler(self, model):
        handler = self._cux_handlers().get(model)
        if not handler or model not in self.env:
            raise UserError(self.env._("%s can't be imported with Smart Import.", model))
        self.env[model].check_access("create")
        return handler

    @api.model
    def _cux_paste(self):
        """The paste engine, with the matching rules of Smart Import (see
        models/paste_engine.py): they do not apply to "Paste from Excel"."""
        return self.env[PASTE_ENGINE].with_context(cux_smart_import=True)

    @api.model
    def _cux_row_model(self, model, handler):
        """Model of the rows: the lines for a document."""
        return (handler.get("document") or {}).get("line_model") or model

    @api.model
    def _cux_attach_extra_images(self, model, record, images):
        """Hook: the pictures of a row after the first one (``images`` are
        base64 strings). By default they are not imported."""
        return 0

    @api.model
    def _cux_extra_images_label(self, model):
        """Hook: label of the extra pictures of a record (the media of a
        product...) when ``_cux_attach_extra_images`` imports them."""
        return False

    @api.model
    def _cux_extra_images_field(self, model):
        """Hook: the one2many holding the extra pictures of a record
        (``product_template_image_ids``): a column titled with its label, as
        the Excel export of Odoo names the column of its images ("Extra
        Product Media/Image"), goes to the extra pictures."""
        return False

    @api.model
    def _cux_import_modes(self):
        """Hook: the modes of ``import_rows``. "create" creates a record for
        every row, "upsert" updates the records found with the key of the
        row and creates the others; other modes never create records."""
        return ["create", "upsert"]

    @api.model
    def _cux_key_fields(self, model, handler):
        """How existing records are found: ``[{"name", "label"}]``.

        A key is a field of the handler, or several fields joined by commas
        ("default_code,name"): a plugin adding such a key matches the rows in
        :meth:`_cux_match_rows`.
        """
        Model = self.env[model]
        return [
            {"name": fname, "label": Model._fields[fname]._description_string(self.env)}
            for fname in handler.get("key_fields", []) if fname in Model._fields
        ]

    def _cux_match_rows(self, Model, handler, key_field, rows):
        """The existing records of the rows, for an update.

        :return: one ``(records, message)`` per row, in the order of ``rows``:
            the records found with the key of the row (none when the row has
            no key), or a message when the row must not be imported
        """
        existing = self._cux_existing(Model, key_field, rows)
        result = []
        for item in rows:
            key = (item.get("values") or {}).get(key_field)
            records = existing.get(key) if key not in (None, False, "") else None
            result.append((records or Model.browse(), None))
        return result

    def _cux_update_values(self, Model, key_field, values):
        """Hook: the values written on a record found with ``key_field``."""
        return values

    def _cux_key_text(self, Model, keys, key_field, values):
        """For the messages: the label of the key, the value of the row, and
        the labels of the fields of the key the row has no value for."""
        fnames = key_field.split(",")
        filled = [fname for fname in fnames if values.get(fname) not in (None, False, "")]
        missing = [
            Model._fields[fname]._description_string(self.env) if fname in Model._fields else fname
            for fname in fnames if fname not in filled
        ]
        return keys.get(key_field, key_field), " / ".join(str(values[fname]) for fname in filled), " + ".join(missing)

    @api.model
    def _cux_image_fields(self, model, handler):
        """Fields a column of pictures can go to: the image fields of the
        model and its custom binary fields (Studio makes image fields as
        binary fields), the field of the handler first.

        :return: ``[{"name", "label", "custom", "image"}]``
        """
        if handler.get("document"):
            return []  # the pictures of the lines of an order are not imported
        Model = self.env[model]
        result = []
        for name, field in Model._fields.items():
            if field.type != "binary" or field.readonly or field.related:
                continue
            custom = bool(getattr(field, "manual", False)) or name.startswith("x_")
            if not (isinstance(field, fields.Image) or custom):
                continue
            if not Model._has_field_access(field, "write"):
                continue
            result.append({
                "name": name,
                "label": field._description_string(self.env),
                "custom": custom,
                "image": isinstance(field, fields.Image),
            })
        main = handler.get("image_field")
        result.sort(key=lambda info: (info["name"] != main, not info["image"], info["label"]))
        return result

    def _cux_image_label_keys(self, model, fname):
        """Keys of the label of a field in every language, and of its name
        (the titles of an export "compatible with the import")."""
        field = self.env[model]._fields[fname]
        keys = {header_key(field.string), header_key(fname)}
        for code, _name in self.env["res.lang"].get_installed():
            keys.add(header_key(field._description_string(self.env(context=dict(self.env.context, lang=code)))))
        keys.discard("")
        return keys

    def _cux_extra_images_keys(self, model):
        fname = self._cux_extra_images_field(model) if self._cux_extra_images_label(model) else False
        if not fname or fname not in self.env[model]._fields:
            return set()
        # its label ("更多的产品素材" in Chinese), and the words of a column of media
        return {key for key in self._cux_image_label_keys(model, fname) if len(key) >= 2} | {"媒体", "素材", "media"}

    def _cux_picture_mapping(self, model, handler, header, picture_cols):
        """Field of each column of pictures: ``{col: field | EXTRA_PICTURES | False}``.

        A title that is the label of an image field ("包装图片") goes to that
        field; the first other column goes to the image of the handler; the
        next ones to a field their title is close to ("包装图" for the field
        "包装图片"), else to the extra pictures when the model has some (else
        they are not imported).
        """
        image_fields = self._cux_image_fields(model, handler)
        if not image_fields or not picture_cols:
            return {}
        names = [info["name"] for info in image_fields]
        keys = {fname: self._cux_image_label_keys(model, fname) for fname in names}
        extra_keys = self._cux_extra_images_keys(model)
        titles = {col: header_key(header[col]) if header and col < len(header) else "" for col in picture_cols}
        result, used = {}, set()
        for col in picture_cols:
            title = titles[col]
            if not title or title in PICTURE_WORDS:
                continue
            if any(key in title for key in extra_keys):
                result[col] = EXTRA_PICTURES  # "额外产品媒体/图像", "product_template_image_ids/image_1920"
                continue
            exact = [fname for fname in names if title in keys[fname] and fname not in used]
            if exact:
                result[col] = exact[0]
                used.add(exact[0])
        main = handler.get("image_field") if handler.get("image_field") in names else names[0]
        for col in picture_cols:
            if col not in result and main not in used:
                result[col] = main
                used.add(main)
        for col in picture_cols:
            if col in result:
                continue
            title = titles[col]
            close = [
                fname for fname in names if fname not in used and title and title not in PICTURE_WORDS
                and any(len(key) >= 2 and (title in key or key in title) for key in keys[fname])
            ]
            if close:
                result[col] = close[0]
                used.add(close[0])
            else:
                result[col] = EXTRA_PICTURES if self._cux_extra_images_label(model) else False
        return result

    @api.model
    def _cux_document_info(self, model, handler):
        """Hook: header fields of a document for the web client."""
        return False

    @api.model
    def _cux_extract_document(self, model, handler, rows, header_row):
        """Hook: partner, reference, dates, notes and total of a document."""
        return False

    def _cux_date_order(self, rows):
        """Hook: whether the dates of a file are written day first or month first."""
        return None

    def _cux_numeric_date(self, text):
        """Hook: ``YYYY-MM-DD`` of a date written with numbers only."""
        return False

    def _cux_is_info_row(self, row):
        """Hook: a row of labels of the document ("Quotation Date",
        "Expiration"... printed in columns above the table), not the titles of
        the table."""
        return False

    def _cux_is_unit(self, text):
        """Whether a text is a unit of measure: a usual unit word, or the name
        of a unit of the database (in any language)."""
        from .paste_engine import PACKAGE_WORDS, UNIT_WORDS  # noqa: PLC0415

        key = to_simplified(text or "").strip(" .()（）").lower()
        if not key:
            return False
        if key in PACKAGE_WORDS or any(key in words for words in UNIT_WORDS.values()):
            return True
        match, record, _candidates = self._cux_paste()._cux_match_record("uom.uom", text, None)
        return bool(record) and match in ("alias", "exact")

    def _cux_split_quantity_units(self, handler, row_model, rows, header_row):
        """Quantities written with their unit ("5.00 Units", "10箱") are split
        in two columns, the quantity and the unit: quotations and orders
        printed by Odoo and by many other programs write them so.

        Only for a column of quantities (by its title, or without title),
        when the table has no column of units.
        """
        Line = self.env[row_model]
        qty_fields = {fname for fname in QTY_FIELDS if fname in Line._fields}
        uom_field = next((fname for fname in UOM_FIELDS if fname in Line._fields), None)
        if header_row < 0 or not qty_fields or not uom_field:
            return rows
        header = rows[header_row]
        synonyms = self._cux_synonyms(handler)
        fields_of = [synonyms.get(header_key(title)) if title.strip() else None for title in header]
        if uom_field in fields_of:
            return rows
        data = [row for row in rows[header_row + 1:] if sum(1 for cell in row if cell.strip()) >= 2]
        for col, title in enumerate(header):
            if title.strip() and fields_of[col] not in qty_fields:
                continue
            cells = [row[col].strip() for row in data if col < len(row) and row[col].strip()]
            hits = [match for match in map(_QTY_UNIT_RE.match, cells) if match]
            if not hits or len(hits) < 0.6 * len(cells):
                continue
            if not all(self._cux_is_unit(unit) for unit in {match.group(2).strip() for match in hits}):
                continue
            chinese = any(_CJK_RE.search(cell) for cell in header) or any(
                _CJK_RE.search(match.group(2)) for match in hits)
            titles = ("数量", "单位") if chinese else ("Quantity", "UoM")
            result = []
            for index, row in enumerate(rows):
                row = list(row) + [""] * (col + 1 - len(row))
                cell, unit = row[col], ""
                if index == header_row:
                    cell, unit = cell.strip() or titles[0], titles[1]
                elif index > header_row:
                    match = _QTY_UNIT_RE.match(cell.strip())
                    if match and sum(1 for c in row if c.strip()) >= 2:
                        cell, unit = match.group(1), match.group(2).strip()
                result.append(row[:col] + [cell, unit] + row[col + 1:])
            return result
        return rows

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @api.model
    def get_target(self, model):
        handler = self._cux_handler(model)
        row_model = self._cux_row_model(model, handler)
        # the fields of the handler first, then every other writable field of
        # the model: fields added by other modules or by Studio need no setup
        main = self._cux_candidates(row_model, handler)
        candidates = []
        for name, info in self._cux_all_candidates(row_model, handler).items():
            candidates.append({
                "name": name,
                "label": info["label"],
                "visible": name in main and main[name]["visible"],
                "group": ("main" if main[name]["visible"] else "other") if name in main else "all",
                "type": info["type"],
                "relation": info["relation"] or False,
                "custom": bool(info.get("custom")),
                "required": bool(info["field"].required),
            })
        key_fields = self._cux_key_fields(model, handler)
        image_fields = self._cux_image_fields(model, handler)
        return {
            "model": model,
            "row_model": row_model,
            "label": self.env["ir.model"]._get(model).name,
            "candidates": candidates,
            "key_fields": key_fields,
            "images": bool(image_fields),
            # where a column of pictures can go
            "image_fields": image_fields,
            "extra_images": self._cux_extra_images_label(model) if image_fields else False,
            "document": self._cux_document_info(model, handler),
            "max_file_size": spreadsheet.MAX_FILE_SIZE,
        }

    @api.model
    def parse(self, model, filename, data):
        """Read a file and keep it on a new import job.

        :param data: the file, base64-encoded
        :return: ``{"job_id", "attachment_id", "sheets", "default_sheet", "kind", "warnings"}``;
            each sheet is ``{"name", "rows", "header_row", "truncated",
            "images", "document"}`` where ``header_row`` is the guessed row of
            the titles (0-based, -1 without titles), ``images`` maps a row
            index to ``{"count", "thumb"}`` and ``document`` is what was read
            around the table of the default sheet (documents only)
        """
        handler = self._cux_handler(model)
        try:
            content = base64.b64decode(data or "")
        except ValueError as e:
            raise UserError(self.env._("The file could not be uploaded.")) from e
        book = self._cux_read(content, filename)
        if not any(sheet.rows for sheet in book.sheets):
            raise UserError(self.env._("The file holds no data."))
        job = self.env["cux.smart.import.job"].create({"name": filename or "file", "res_model": model})
        job.attachment_id = self.env["ir.attachment"].create({
            "name": filename or "file",
            "raw": content,
            "res_model": job._name,
            "res_id": job.id,
        })
        row_model = self._cux_row_model(model, handler)
        cands = self._cux_candidates(row_model, handler)
        with_images = bool(self._cux_image_fields(model, handler))
        thumbs_left = [MAX_THUMBS]
        sheets, scores = [], []
        for sheet in book.sheets:
            header_row, hits = self._cux_header_row(sheet.rows, cands, handler)
            rows = sheet.rows
            if handler.get("document") and not sheet.images:
                rows = self._cux_split_quantity_units(handler, row_model, rows, header_row)
            sheets.append({
                "name": sheet.name,
                "rows": rows,
                "header_row": header_row,
                "truncated": sheet.truncated,
                "images": self._cux_thumbs(book, sheet, thumbs_left) if with_images else {},
                # "dmy" / "mdy" when the dates of the sheet tell it
                "date_order": self._cux_date_order(rows),
                "document": False,
            })
            data_rows = sum(1 for row in sheet.rows[header_row + 1:] if sum(1 for c in row if c.strip()) >= 2)
            scores.append((hits, data_rows))
        default = max(range(len(sheets)), key=lambda i: (scores[i][0] >= 2, scores[i][1], scores[i][0], -i))
        if handler.get("document"):
            sheet = sheets[default]
            sheet["document"] = self._cux_extract_document(model, handler, sheet["rows"], sheet["header_row"])
        warnings = self._cux_book_warnings(book)
        if any(sheet.truncated for sheet in book.sheets):
            warnings.append(self.env._(
                "Only the first %s rows of a sheet are read.", spreadsheet.MAX_ROWS,
            ))
        return {
            "job_id": job.id,
            # the file itself, shown next to the preview ("View the original")
            "attachment_id": job.attachment_id.id,
            "sheets": sheets,
            "default_sheet": default,
            "kind": book.kind,
            "warnings": warnings,
        }

    @api.model
    def analyze(self, model, rows, has_header, partner_id=False, picture_cols=None):
        """Propose a field for each column.

        The matching of "Paste from Excel" (remembered layouts, titles,
        content), completed with the synonyms of the handler, then with its
        rules for the name and the code columns. A remembered layout is kept
        as it is.

        :param rows: the header row (when ``has_header``) and the data rows
        :param picture_cols: the columns that hold pictures
        :return: as ``cux.paste.engine.analyze``, with ``picture_mapping``:
            ``{col: image field | "__extra__" | False}``
        """
        handler = self._cux_handler(model)
        row_model = self._cux_row_model(model, handler)
        cands = self._cux_candidates(row_model, handler)
        candidates = [{"name": name, "label": info["label"], "visible": info["visible"]}
                      for name, info in cands.items()]
        doc_relation = (handler.get("document") or {}).get("relation_field")
        if has_header and rows:
            # titles in Traditional Chinese are matched as Simplified ones
            rows = [[to_simplified(cell) for cell in rows[0]]] + list(rows[1:])
        result = self._cux_paste().analyze(
            row_model, rows, candidates, context_key=CONTEXT_KEY,
            partner_id=partner_id or False, force_header=bool(has_header),
            exclude=[doc_relation] if doc_relation else None,
        )
        header = rows[0] if has_header and rows else None
        # Any writable field of the model can be chosen for a column. A field
        # that is not one of the handler is only proposed when the choice is
        # sure: remembered, or the title of the column is the label of the
        # field (a custom field "项目号" for a column "项目号"); never guessed
        # from the content or from a partial match.
        all_cands = self._cux_all_candidates(row_model, handler)
        for col, fname in enumerate(result["mapping"]):
            if not fname or fname in cands:
                continue
            info = all_cands.get(fname)
            sure = result["source"][col] in ("memory", "learned") or (
                info and header and col < len(header)
                and pp.norm_header(header[col]) in info.get("own_terms", ())
            )
            if not sure:
                result["mapping"][col], result["source"][col] = False, False
        if "memory" not in result["source"]:
            data = rows[1:] if header else rows
            self._cux_adjust_mapping(handler, row_model, header, data, result)
        if handler.get("document"):
            self._cux_drop_unknown_taxes(row_model, rows[1:] if header else rows, result, partner_id)
        result["picture_mapping"] = {
            str(col): value for col, value in self._cux_picture_mapping(
                model, handler, header, [int(col) for col in picture_cols or []],
            ).items()
        }
        return result

    @api.model
    def extract_document(self, job_id, sheet_index, header_row):
        """What is read around the table of a sheet: partner, references,
        dates, notes and total (documents only)."""
        job = self.env["cux.smart.import.job"].browse(job_id).exists()
        if not job:
            raise UserError(self.env._("This import does not exist anymore."))
        handler = self._cux_handler(job.res_model)
        if not handler.get("document"):
            return False
        book = self._cux_job_book(job)
        if not 0 <= sheet_index < len(book.sheets):
            return False
        rows = book.sheets[sheet_index].rows
        return self._cux_extract_document(job.res_model, handler, rows, header_row)

    @api.model
    def import_rows(self, job_id, sheet_index, header_row, rows, options=None):
        """Create or update the records of a chunk of rows.

        :param header_row: row of the titles (0-based), or -1 without titles
        :param rows: ``[{"row": index of the row in the sheet, "values": {...}}]``
            with values in write format, as given by ``resolve``
        :param options: ``{"mode": "create" | "upsert" | ..., "key_field": key,
            "sheet_name": name, "picture_mapping": {col: field | "__extra__"}}``
            (modes: :meth:`_cux_import_modes`, keys: :meth:`_cux_key_fields`);
            without ``picture_mapping``, all the pictures of a row go to the
            image field of the handler
        :return: ``{"created", "updated", "images", "errors": [{"row", "message"}],
            "warnings": [...]}``
        """
        options = options or {}
        job = self._cux_job_for_import(job_id)
        model = job.res_model
        handler = self._cux_handler(model)
        Model = self.env[model]
        mode = options.get("mode") if options.get("mode") in self._cux_import_modes() else "create"
        key_field = options.get("key_field") if mode != "create" else False
        keys = {key["name"]: key["label"] for key in self._cux_key_fields(model, handler)}
        if mode != "create" and key_field not in keys:
            raise UserError(self.env._("Records can't be matched on %s.", key_field or "-"))

        errors, warnings = [], []
        to_create, to_update = [], []
        if key_field:
            matched = self._cux_match_rows(Model, handler, key_field, rows)
        else:
            matched = [(Model.browse(), None)] * len(rows)
        for item, (matches, message) in zip(rows, matched):
            values = dict(item.get("values") or {})
            if message:
                errors.append({"row": item["row"], "message": message})
            elif len(matches) > 1:
                label, key, _missing = self._cux_key_text(Model, keys, key_field, values)
                errors.append({"row": item["row"], "message": self.env._(
                    "Several records have %(field)s “%(value)s”: none is updated.", field=label, value=key,
                )})
            elif matches:
                to_update.append((item["row"], matches, self._cux_update_values(Model, key_field, values)))
            elif mode in ("create", "upsert"):
                to_create.append((item["row"], values))
            else:
                # the other modes update existing records only
                label, key, missing = self._cux_key_text(Model, keys, key_field, values)
                errors.append({"row": item["row"], "message": self.env._(
                    "The row has no %s: it is not imported.", missing,
                ) if missing else self.env._(
                    "No existing record has %(field)s “%(value)s”: the row is not imported.",
                    field=label, value=key,
                )})

        done = []  # (row, record)
        updated = self._cux_update(Model, to_update, errors)
        done += updated
        created = self._cux_create(Model, to_create, errors)
        done += created

        image_count = 0
        if done:
            image_count = self._cux_import_images(
                job, model, handler, sheet_index, options.get("picture_mapping"), done, warnings,
            )

        errors.sort(key=lambda error: error["row"])
        job.write({
            "state": "done",
            "sheet_name": options.get("sheet_name") or job.sheet_name or False,
            "header_row": header_row + 1 if header_row is not None and header_row >= 0 else 0,
            "mode": mode,
            "key_field": key_field or False,
            "created_ids": (job.created_ids or []) + [record.id for _row, record in created],
            "updated_ids": (job.updated_ids or []) + [record.id for _row, record in updated],
            "created_count": job.created_count + len(created),
            "updated_count": job.updated_count + len(updated),
            "error_count": job.error_count + len(errors),
            "image_count": job.image_count + image_count,
        })
        job._cux_add_log([
            self.env._("Row %(row)s: %(message)s", row=error["row"] + 1, message=error["message"])
            for error in errors
        ] + warnings)
        return {
            "created": len(created),
            "updated": len(updated),
            "images": image_count,
            "errors": errors,
            "warnings": warnings,
        }

    @api.model
    def undo(self, job_id):
        job = self.env["cux.smart.import.job"].browse(job_id).exists()
        if job:
            job.action_undo()
        return True

    @api.model
    def remember(self, job_id, header, kinds, mapping, picks=None, partner_id=False):
        """Remember the column layout and the records picked by hand."""
        job = self.env["cux.smart.import.job"].browse(job_id).exists()
        if not job:
            return False
        handler = self._cux_handler(job.res_model)
        # the layout is kept under the titles as analyze() sees them
        header = [to_simplified(cell) for cell in header or []]
        return self._cux_paste().remember(
            self._cux_row_model(job.res_model, handler), CONTEXT_KEY, partner_id or False,
            bool(header), header, kinds, mapping, picks,
        )

    # ------------------------------------------------------------------
    # Reading the file
    # ------------------------------------------------------------------

    def _cux_read(self, content, filename):
        try:
            return spreadsheet.read_file(content, filename)
        except spreadsheet.SpreadsheetError as e:
            messages = {
                "empty": self.env._("The file is empty."),
                "too_large": self.env._(
                    "The file is too large: the limit is %s MB.",
                    spreadsheet.MAX_FILE_SIZE // (1024 * 1024),
                ),
                "unsupported": self.env._(
                    "Unsupported file: choose an Excel (.xlsx, .xls), CSV, Word (.docx) or PDF file."
                ),
                "damaged": self.env._("The file is damaged, or its format is not the one of its name."),
                "scanned": self.env._(
                    "This PDF holds no text, only images (a scan or a photo): it can't be read yet. "
                    "Ask for the original file (Excel, Word, or a PDF printed from a program)."
                ),
                "encrypted": self.env._("This PDF is protected by a password: remove the protection first."),
            }
            message = messages.get(e.code) or self.env._("This file can't be read: %s", e.details or e.code)
            raise UserError(message) from e

    def _cux_book_warnings(self, book):
        messages = {
            "xls_pictures": self.env._(
                "Pictures are not read from .xls files: save the file as .xlsx to import them."
            ),
        }
        return [messages.get(code, code) for code in book.warnings]

    def _cux_job_book(self, job):
        if not job.attachment_id:
            raise UserError(self.env._("The file of this import was deleted."))
        return self._cux_read(job.attachment_id.raw, job.name)

    def _cux_job_for_import(self, job_id):
        job = self.env["cux.smart.import.job"].browse(job_id).exists()
        if not job:
            raise UserError(self.env._("This import does not exist anymore."))
        job.check_access("write")
        if job.state == "undone":
            raise UserError(self.env._("This import was undone: upload the file again."))
        return job

    # ------------------------------------------------------------------
    # Columns
    # ------------------------------------------------------------------

    def _cux_paste_candidates(self, Model, wanted, all_fields=False, exclude=None):
        """``cux.paste.engine._cux_candidates``, computed once per request.

        Building the candidates reads the labels of the fields in every
        installed language: it is the slowest part of the matching, and the
        same lists are needed many times while a file is read.
        """
        key = (
            "cux_smart_import_candidates", Model._name, tuple(c["name"] for c in wanted),
            bool(all_fields), tuple(sorted(exclude or ())), self.env.lang, self.env.uid,
        )
        cache = self.env.cr.cache
        if key not in cache:
            cache[key] = self._cux_paste()._cux_candidates(
                Model, wanted, all_fields=all_fields, exclude=exclude or None,
            )
        return cache[key]

    def _cux_candidates(self, row_model, handler):
        """Fields a column can be mapped to, as the paste engine sees them."""
        Model = self.env[row_model]
        wanted = [cand for cand in handler["candidates"] if cand["name"] in Model._fields]
        usable = self._cux_paste_candidates(Model, wanted)
        result = {}
        for cand in wanted:
            info = usable.get(cand["name"])
            if info:
                result[cand["name"]] = dict(info, visible=cand.get("visible", True))
        return result

    def _cux_all_candidates(self, row_model, handler):
        """Every field a column can be mapped to: the fields of the handler,
        then the other writable fields of the model the user can access."""
        Model = self.env[row_model]
        wanted = [cand for cand in handler["candidates"] if cand["name"] in Model._fields]
        relation = (handler.get("document") or {}).get("relation_field")
        return self._cux_paste_candidates(
            Model, wanted, all_fields=True, exclude=[relation] if relation else None,
        )

    def _cux_synonyms(self, handler):
        """``{header key: field}`` of the handler, ``False`` for ignored titles."""
        keys = {header_key(word): False for word in IGNORED_HEADERS}
        for fname, words in (handler.get("synonyms") or {}).items():
            for word in words:
                keys[header_key(word)] = fname
        keys.pop("", None)
        return keys

    def _cux_label_keys(self, cands):
        """Header keys of the field labels, in every installed language."""
        cache_key = ("cux_smart_import_label_keys", tuple(sorted(cands)), self.env.lang)
        if cache_key in self.env.cr.cache:
            return self.env.cr.cache[cache_key]
        keys = set()
        for info in cands.values():
            field = info["field"]
            keys.add(header_key(info["label"]))
            keys.add(header_key(field.string))
            for code, _name in self.env["res.lang"].get_installed():
                keys.add(header_key(field._description_string(self.env(context=dict(self.env.context, lang=code)))))
        keys.discard("")
        self.env.cr.cache[cache_key] = keys
        return keys

    def _cux_header_hits(self, row, keys):
        hits = 0
        for cell in row:
            if cell.strip() and len(cell) <= 40 and header_key(cell) in keys:
                hits += 1
        return hits

    def _cux_drop_unknown_taxes(self, row_model, data, result, partner_id):
        """The taxes of a document are named by the other party ("13% VAT",
        "0% Exports"): the column is only used when every name is one of our
        taxes. Otherwise the taxes of the products apply, as on a new line."""
        Line = self.env[row_model]
        for col, fname in enumerate(result["mapping"]):
            field = Line._fields.get(fname) if fname else None
            if not field or getattr(field, "comodel_name", None) != "account.tax" or result["source"][col] in ("memory", "learned"):
                continue
            values = list(dict.fromkeys(
                row[col].strip() for row in data
                if col < len(row) and row[col].strip() and sum(1 for cell in row if cell.strip()) >= 2
            ))[:30]
            if not values:
                continue
            resolved = self._cux_paste().resolve(row_model, [[value] for value in values], [fname],
                                                 partner_id=partner_id or False)
            cells = [(row.get("cells") or {}).get("0") for row in resolved["rows"]]
            if any(not cell or cell.get("status") != "ok" or cell.get("value") is None for cell in cells):
                result["mapping"][col], result["source"][col] = False, False

    def _cux_header_row(self, rows, cands, handler):
        """Row of the column titles: the row whose cells match the most field
        labels and synonyms, or the shape-based guess when none matches; -1
        when the file has no titles. Returns ``(row, hits)``."""
        keys = set(self._cux_synonyms(handler)) | self._cux_label_keys(cands)
        best, best_hits = None, 1
        for index, row in enumerate(rows[:HEADER_SCAN + 20]):
            if sum(1 for cell in row if cell.strip()) < 2:
                continue
            if self._cux_is_info_row(row):
                continue
            hits = self._cux_header_hits(row, keys)
            if hits > best_hits:
                best, best_hits = index, hits
        if best is not None:
            return best, best_hits
        guess = spreadsheet.guess_header_row(rows, HEADER_SCAN)
        return (-1, 0) if guess is None else (guess, 0)

    def _cux_adjust_mapping(self, handler, row_model, header, data, result):
        mapping, source = result["mapping"], result["source"]
        if header:
            synonyms = self._cux_synonyms(handler)
            claimed = {}
            for col, cell in enumerate(header):
                key = header_key(cell)
                if col >= len(mapping) or key not in synonyms:
                    continue
                fname = synonyms[key]
                if fname is False:
                    mapping[col], source[col] = False, "ignored"
                elif fname not in claimed.values():
                    claimed[col] = fname
            cands = self._cux_candidates(row_model, handler)
            for col, fname in claimed.items():
                if fname not in cands:
                    continue
                for other, current in enumerate(mapping):
                    if current == fname and other != col and other not in claimed:
                        mapping[other], source[other] = False, False
                mapping[col], source[col] = fname, "header"
        self._cux_date_columns(row_model, data, mapping, source)
        self._cux_product_column(handler, row_model, data, mapping, source, bool(header))
        self._cux_name_and_code_columns(handler, data, mapping, source)

    def _cux_date_columns(self, row_model, data, mapping, source):
        """A "交期" column holding "7天" is a lead time, not a date: a date
        field only keeps a column whose values are mostly dates."""
        Model = self.env[row_model]
        lang = get_lang(self.env)
        for col, fname in enumerate(mapping):
            field = Model._fields.get(fname) if fname else None
            if not field or field.type not in ("date", "datetime"):
                continue
            texts = [row[col].strip() for row in data[:30] if col < len(row) and row[col].strip()]
            texts = [t for t in texts if not pp.looks_like_total(t)]
            if not texts:
                continue
            dates = 0
            for text in texts:
                try:
                    pp.parse_date(text, lang.date_format)
                    dates += 1
                except ValueError:
                    pass
            if dates < 0.5 * len(texts):
                mapping[col], source[col] = False, False

    def _cux_product_column(self, handler, row_model, data, mapping, source, has_header=False):
        """Lines need a product: the column whose values are found as
        products (codes, then names), else the description column.

        The description of the file stays on the line when the product is
        found by another column: the product is shown next to it (Odoo 20
        lines keep the product and a free description apart).
        """
        pfield = handler.get("product_field")
        Model = self.env[row_model]
        if not pfield or pfield not in Model._fields:
            return
        description = handler.get("line_name_field")
        if pfield in mapping:
            # the product is known: a column of texts with an unknown title
            # ("内部流水": A1, A2) is not taken for the description of the line
            if description in mapping:
                col = mapping.index(description)
                if source[col] == "content" and has_header:
                    mapping[col], source[col] = False, False
            return
        comodel = Model._fields[pfield].comodel_name
        Paste = self._cux_paste()
        best, best_score = None, 0.5
        for col in range(len(mapping)):
            if source[col] == "ignored" or mapping[col] not in (False, description):
                continue
            texts = [row[col].strip() for row in data[:12] if col < len(row) and row[col].strip()]
            texts = [t for t in texts if not pp.looks_like_total(t)]
            if not texts:
                continue
            found = sum(
                1 for text in texts
                if Paste._cux_match_record(comodel, text, None, quick=True)[0] in ("alias", "exact", "fuzzy")
            )
            score = found / len(texts)
            if score > best_score or (score == best_score and best is not None and mapping[col] is False):
                best, best_score = col, score
        if best is None and description in mapping:
            best = mapping.index(description)
        if best is not None:
            mapping[best], source[best] = pfield, "content"

    def _cux_name_and_code_columns(self, handler, data, mapping, source):
        """The name is required: without a name column, the description
        column, or the text column, is the name. A column of codes (FAS-M8,
        A1023) is the internal reference rather than the name."""
        name_field, code_field = handler.get("name_field"), handler.get("code_field")
        if not name_field:
            return
        ncols = len(mapping)

        def values(col):
            return [row[col].strip() for row in data[:50] if col < len(row) and row[col].strip()]

        def code_like(col):
            texts = values(col)
            return len(texts) >= 2 and sum(
                1 for t in texts if _CODE_RE.match(t) and any(c.isdigit() for c in t)
            ) >= 0.8 * len(texts)

        def text_like(col):
            texts = values(col)
            return len(texts) >= 1 and sum(1 for t in texts if not looks_numeric(t)) >= 0.8 * len(texts)

        if code_field and code_field not in mapping:
            for col in range(ncols):
                if mapping[col] in (False, name_field) and source[col] != "ignored" and code_like(col):
                    if mapping[col] == name_field:
                        mapping[col] = False
                    mapping[col], source[col] = code_field, "content"
                    break
        if name_field not in mapping:
            fallback = [f for f in handler.get("name_fallback", []) if f in mapping]
            if fallback:
                col = mapping.index(fallback[0])
                mapping[col], source[col] = name_field, "content"
            else:
                free = [c for c in range(ncols) if not mapping[c] and source[c] != "ignored" and text_like(c)]
                if free:
                    col = max(free, key=lambda c: sum(len(t) for t in values(c)))
                    mapping[col], source[col] = name_field, "content"

    # ------------------------------------------------------------------
    # Pictures
    # ------------------------------------------------------------------

    def _cux_thumbs(self, book, sheet, thumbs_left):
        """``{row: {"count", "thumb", "cols": {col: [thumb, ...]}}}``: the
        pictures stay in the column they are in, as in the file."""
        result = {}
        width = max((len(row) for row in sheet.rows), default=1) or 1
        for row, refs in sorted(sheet.images.items()):
            cols = {}
            for ref in refs:
                thumb = False
                if thumbs_left[0] > 0:
                    thumbs_left[0] -= 1
                    thumb = self._cux_thumb(book.image_data(ref))
                cols.setdefault(str(min(ref.col, width - 1)), []).append(thumb)
            first = next(iter(cols.values()))[0] if cols else False
            result[str(row)] = {"count": len(refs), "thumb": first, "cols": cols}
        return result

    def _cux_thumb(self, data):
        try:
            small = image_process(data, size=THUMB_SIZE, output_format="PNG")
        except (UserError, ValueError, OSError):
            return False
        return "data:image/png;base64," + base64.b64encode(small).decode() if small else False

    # ------------------------------------------------------------------
    # Writing the records
    # ------------------------------------------------------------------

    def _cux_existing(self, Model, key_field, rows):
        keys = {
            (item.get("values") or {}).get(key_field)
            for item in rows
        } - {None, False, ""}
        found = {}
        if not keys:
            return found
        domain = [(key_field, "in", list(keys))]
        if "active" in Model._fields:
            domain = ["|", ("active", "=", True), ("active", "=", False)] + domain
        for record in Model.search(domain):
            found.setdefault(record[key_field], Model.browse())
            found[record[key_field]] |= record
        return found

    def _cux_update(self, Model, to_update, errors):
        updated = []
        for row, record, values in to_update:
            try:
                with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                    record.write(values)
                    self.env.flush_all()
                updated.append((row, record))
            except (UserError, ValidationError, AccessError, ValueError, psycopg2.Error) as e:
                errors.append({"row": row, "message": error_message(e)})
        return updated

    def _cux_create(self, Model, to_create, errors):
        if not to_create:
            return []
        fnames = sorted({fname for _row, values in to_create for fname in values})
        spec = {fname: {} for fname in fnames if fname in Model._fields}
        result = self._cux_paste().create_records(
            Model._name, spec, [values for _row, values in to_create],
        )
        failed = {error["index"] for error in result["errors"]}
        for error in result["errors"]:
            errors.append({"row": to_create[error["index"]][0], "message": error["message"]})
        rows = [row for index, (row, _values) in enumerate(to_create) if index not in failed]
        records = Model.browse(result["ids"])
        return list(zip(rows, records))

    def _cux_same_picture(self, record, fname, data):
        """Whether the image ``fname`` of ``record`` already shows the picture
        ``data``: a file exported from Odoo and imported back does not write
        its pictures again (they are smaller copies of the images)."""
        if not record[fname]:
            return False
        return pictures.same(pictures.signature(data), self._cux_picture_signature(record, fname))

    def _cux_picture_signature(self, record, fname):
        """Signature of an image field, read from its smallest copy
        (``image_128`` of ``image_1920``) when the model keeps one."""
        field = record._fields[fname]
        match = re.match(r"^(.*?)\d+$", fname)
        if match and isinstance(field, fields.Image):
            for size in (128, 256, 512):
                small = record._fields.get(f"{match.group(1)}{size}")
                if isinstance(small, fields.Image) and small.max_width == size and record[small.name]:
                    return pictures.signature(record[small.name].content)
        value = record[fname]
        return pictures.signature(value.content if hasattr(value, "content") else base64.b64decode(value))

    def _cux_import_images(self, job, model, handler, sheet_index, picture_mapping, done, warnings):
        """Write the pictures of the rows: those of each column to its field.

        In a column, the first picture of a cell goes to the field, the next
        ones to the extra pictures (when the model has some).
        """
        allowed = {info["name"] for info in self._cux_image_fields(model, handler)}
        if not allowed:
            return 0
        if picture_mapping is None:
            main = handler.get("image_field") if handler.get("image_field") in allowed else None
            columns = None  # every picture of the row, as one cell
        else:
            columns = {}
            for col, target in picture_mapping.items():
                if target in allowed or (target == EXTRA_PICTURES and self._cux_extra_images_label(model)):
                    columns[int(col)] = target
            if not columns:
                return 0
        book = self._cux_job_book(job)
        if not 0 <= sheet_index < len(book.sheets):
            return 0
        sheet = book.sheets[sheet_index]
        width = max((len(row) for row in sheet.rows), default=1) or 1
        count = 0
        for row, record in done:
            cells = {}  # target -> [base64 pictures]
            for ref in sheet.images.get(row) or []:
                if columns is None:
                    target = main or EXTRA_PICTURES
                else:
                    target = columns.get(min(ref.col, width - 1))
                    if not target:
                        continue
                data = book.image_data(ref)
                try:
                    ImageProcess(data)
                except (UserError, ValueError, OSError):
                    warnings.append(self.env._(
                        "Row %(row)s: a picture in an unsupported format is skipped (%(path)s).",
                        row=row + 1, path=ref.path.rsplit("/", 1)[-1],
                    ))
                    continue
                cells.setdefault(target, []).append((data, base64.b64encode(data).decode()))
            if not cells:
                continue
            vals, extra = {}, []
            for target, images in cells.items():
                if target == EXTRA_PICTURES:
                    extra += [image for _data, image in images]
                    continue
                if not self._cux_same_picture(record, target, images[0][0]):
                    vals[target] = images[0][1]
                extra += [image for _data, image in images[1:]]
            try:
                with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                    if vals:
                        record.write(vals)
                        count += len(vals)
                    if extra:
                        count += self._cux_attach_extra_images(model, record, extra)
                    self.env.flush_all()
            except (UserError, ValidationError, AccessError, ValueError, psycopg2.Error) as e:
                warnings.append(self.env._(
                    "Row %(row)s: the picture is not imported: %(error)s",
                    row=row + 1, error=error_message(e),
                ))
        return count

def error_message(error):
    """The message of an exception, for the user."""
    return (getattr(error, "args", None) or [False])[0] or str(error)


def looks_numeric(text):
    try:
        pp.parse_number(text)
        return True
    except ValueError:
        return False
