import copy
import difflib
import itertools
import logging
import os
import re
import threading

import psycopg2
import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.orm.domains import DomainAnd, DomainCondition
from odoo.tools import mute_logger, plaintext2html
from odoo.tools.misc import get_lang

from odoo.addons.web.models.models import RecordSnapshot
from odoo.modules.module import get_module_path

from . import paste_parsers as pp
from .paste_vocabulary import (
    CANONICAL_FIELDS,
    EXCLUDED_FIELDS,
    EXCLUDED_PREFIXES,
    FIELD_LABEL_LANGUAGES,
    IGNORED_HEADERS,
    MODEL_WORDS,
    NO_QUICK_CREATE,
    ROLE_BY_COMODEL,
    ROLE_BY_NAME,
    ROLE_EXCLUDED_WORDS,
    ROLE_RANK,
    ROLE_WORDS,
    TYPE_RANK,
    UNIT_WORDS,
)

_logger = logging.getLogger(__name__)

SUPPORTED_TYPES = {
    "char", "text", "html", "integer", "float", "monetary", "boolean",
    "date", "datetime", "selection", "many2one", "many2many",
}
NUMERIC_TYPES = {"integer", "float", "monetary"}
MAX_ROWS = 1000
MAX_COLUMNS = 60
SAMPLE_SIZE = 5
CANDIDATE_LIMIT = 8
HEADER_THRESHOLD = 0.65
SUGGESTION_THRESHOLD = 0.45
SUGGESTION_COUNT = 6
IDENTIFIER_FIELDS = ("default_code", "barcode", "code", "ref", "reference")
# what is inside brackets in a header is a unit or a precision: "单价(元)"
_BRACKETS_RE = re.compile(r"[(（\[【{].*?[)）\]】}]")


# labels of the fields in other languages, read once from the translation
# files of the modules: {(model, modules): {field name: {folded label}}}
_PO_LABELS = {}
_PO_LABELS_LOCK = threading.Lock()


def _read_po_field_labels(path, prefixes):
    """{xmlid: label} for the field labels of a translation file.

    A small reader: only the entries that translate a field label are kept,
    the other entries of the file (often thousands) are skipped.
    """
    labels = {}
    refs, msgid, msgstr, part = [], None, None, None

    def flush():
        if refs and msgstr:
            for ref in refs:
                labels[ref] = msgstr

    try:
        handle = open(path, encoding="utf-8")
    except OSError:
        return labels
    with handle:
        for line in handle:
            if line.startswith("#:"):
                if msgid is not None:
                    flush()
                    refs, msgid, msgstr, part = [], None, None, None
                for item in line[2:].split():
                    if item.startswith("model:ir.model.fields,field_description:"):
                        xmlid = item.split(":", 2)[2]
                        if xmlid.split(".", 1)[-1].startswith(prefixes):
                            refs.append(xmlid)
            elif line.startswith("msgid "):
                msgid, part = line[6:].strip().strip('"'), "msgid"
            elif line.startswith("msgstr "):
                msgstr, part = line[7:].strip().strip('"'), "msgstr"
            elif line.startswith('"') and part == "msgstr" and msgstr is not None:
                msgstr += line.strip().strip('"')
            elif not line.strip():
                flush()
                refs, msgid, msgstr, part = [], None, None, None
        flush()
    return labels


def _comodel(field):
    """Model of a relational field; non-relational fields have none."""
    return getattr(field, "comodel_name", None) or False


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class CuxPasteEngine(models.AbstractModel):
    """Turn rows copied from a spreadsheet into Odoo records.

    The web client parses the clipboard and calls, in order:

    * ``analyze``: detect the header row and propose a field for each column;
    * ``resolve``: convert every cell (numbers, dates, records by name);
    * ``build_lines`` (lines of a document) or ``create_records`` (list view):
      replay the values field by field through the standard ``onchange``, as
      if a user typed them, so prices, taxes, units and descriptions come out
      exactly as with a manual entry;
    * ``remember``: store the confirmed layout and the records picked by hand.
    """

    _name = "cux.paste.engine"
    _description = "Paste from Excel Engine"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @api.model
    def analyze(self, model, rows, candidates, context_key=False, partner_id=False,
                force_header=None, exclude=None):
        """Propose a field for each pasted column.

        Every writable field of the model can receive a column, custom fields
        included; the columns of the list come first.

        :param candidates: ``[{"name", "label", "visible"}]`` the fields shown
            in the list the rows are pasted into
        :param force_header: when not ``None``, whether the first row is a
            header (the user toggled it) instead of detecting it
        :param exclude: fields that must not be proposed (the field pointing
            to the document the lines belong to)
        :return: ``{"has_header", "mapping", "source", "kinds", "layout",
            "fields", "suggestions"}`` where ``mapping`` holds a field name or
            ``False`` per column, ``source`` how it was found
            (memory/header/content), ``kinds`` the content of each column
            (n=number, d=date, t=text, p=pictures, e=empty), ``fields`` every field a
            column can be mapped to and ``suggestions`` the best fields for
            each column
        """
        Model = self._cux_model(model)
        rows = self._cux_clean_rows(rows)
        ncols = max((len(row) for row in rows), default=0)
        cands = self._cux_candidates(Model, candidates, all_fields=True, exclude=exclude)
        result = {
            "has_header": False,
            "mapping": [False] * ncols,
            "source": [False] * ncols,
            "kinds": ["e"] * ncols,
            "layout": False,
            "fields": self._cux_fields_info(cands),
            "suggestions": [[] for _col in range(ncols)],
        }
        if not rows or not cands:
            return result
        partner = self._cux_partner(partner_id)
        lang = self._cux_lang()
        all_scores = [self._cux_header_scores(cell, cands) for cell in rows[0]]
        head_keys = [pp.norm_header(cell) for cell in rows[0]]
        learned = self.env["cux.paste.header"]._cux_lookup_many(model, head_keys, partner)
        for col, key in enumerate(head_keys):
            fname = learned.get(key)
            if fname and fname in cands:
                # what a user chose before for this title beats any guess
                all_scores[col] = [(1.5, 99, 0, fname)] + [
                    entry for entry in all_scores[col] if entry[3] != fname
                ]
        header_scores = [
            [entry for entry in scores if entry[0] >= HEADER_THRESHOLD] for scores in all_scores
        ]
        if force_header is None:
            has_header = self._cux_detect_header(rows, header_scores, lang)
        else:
            has_header = bool(force_header) and len(rows) > 1
        data_rows = rows[1:] if has_header else rows
        profiles = self._cux_profiles(data_rows, ncols, lang)
        result["kinds"] = [profile["kind"] for profile in profiles]
        signature = self._cux_signature(rows[0] if has_header else None, profiles)

        layout = self.env["cux.paste.layout"]._cux_find(model, context_key, partner, signature)
        if layout and self._cux_valid_mapping(layout.mapping, ncols, cands):
            # False: a column the user ignored; None: no field was chosen for
            # it, it is guessed again
            guess = [fname is None for fname in layout.mapping]
            mapping = [fname or False for fname in layout.mapping]
            source = ["memory" if fname else (False if guess[col] else "ignored")
                      for col, fname in enumerate(mapping)]
            result["layout"] = layout.id
            for col, profile in enumerate(profiles):
                if profile["kind"] == "p":
                    mapping[col], source[col] = False, "picture"
                elif has_header and guess[col] and (
                    head_keys[col] in IGNORED_HEADERS or learned.get(head_keys[col], None) is False
                ):
                    # row numbers, and titles the user chose to ignore
                    source[col] = "ignored"
            if any(guess):
                self._cux_assign_from_content(
                    cands, data_rows, profiles, mapping, source, partner, has_header=has_header,
                )
        else:
            mapping = [False] * ncols
            source = [False] * ncols
            if has_header:
                for col, key in enumerate(head_keys):
                    # row numbers, and the titles a user chose to ignore
                    if key in IGNORED_HEADERS or learned.get(key, None) is False:
                        source[col] = "ignored"
                        header_scores[col] = []
            # pictures placed in cells come as a formula holding their
            # number: such a column is no text to paste into a field
            for col, profile in enumerate(profiles):
                if profile["kind"] == "p":
                    source[col] = "picture"
                    header_scores[col] = []
            if has_header:
                self._cux_assign_from_header(header_scores, cands, mapping, source, profiles)
                for col, key in enumerate(head_keys):
                    if mapping[col] and learned.get(key) == mapping[col]:
                        source[col] = "learned"
            self._cux_assign_from_content(
                cands, data_rows, profiles, mapping, source, partner, has_header=has_header,
            )
        result.update(
            has_header=has_header,
            mapping=mapping,
            source=source,
            suggestions=self._cux_suggestions(
                cands, all_scores if has_header else None, profiles, mapping,
            ),
        )
        return result

    @api.model
    def resolve(self, model, rows, mapping, partner_id=False):
        """Convert the cells of the data rows with the chosen mapping.

        A cell that has a content which cannot be read (a number, a date, a
        record that is not found) is an error of its row: nothing pasted is
        dropped silently.

        :return: ``{"rows", "required", "creatable", "numbers"}`` with, per
            row, its status (ok/warning/error/total/empty) and its cells;
            ``required`` the fields a row cannot do without; ``creatable``
            the many2one fields whose missing records can be created
            ("quick": from the pasted name, "form": from their form only);
            ``numbers`` the numeric value of every cell of every column,
            mapped or not, to check the totals
        """
        Model = self._cux_model(model)
        rows = self._cux_clean_rows(rows)
        partner = self._cux_partner(partner_id)
        lang = self._cux_lang()
        cands = self._cux_candidates(Model, [{"name": f} for f in mapping if f])
        mapping = [fname if fname in cands else False for fname in mapping]
        required = self._cux_required_fields(Model, cands, mapping)
        cache = {}
        out, numbers = [], []
        for row in rows:
            cells = {}
            for col, fname in enumerate(mapping):
                if not fname:
                    continue
                text = row[col] if col < len(row) else ""
                # "无" is no value, except in a yes/no column where it is "no"
                if pp.is_empty(text) and not (
                    cands[fname]["type"] == "boolean" and pp.clean(text).lower() in pp.FALSE_WORDS
                ):
                    continue
                key = (col, text)
                if key not in cache:
                    cache[key] = self._cux_parse_cell(cands[fname], text, partner, lang)
                cells[col] = cache[key]
            out.append(self._cux_row_status(cells, mapping, required, cands, row))
            numbers.append([self._cux_number(cell, lang) for cell in row])
        creatable = {
            fname: self._cux_creatable(self.env[cand["relation"]])
            for fname, cand in cands.items()
            if cand["type"] == "many2one" and cand["relation"] in self.env
        }
        return {
            "rows": out,
            "required": sorted(required),
            "creatable": creatable,
            "numbers": numbers,
        }

    @api.model
    def create_missing(self, model, field_name, texts):
        """Create the records of a many2one field that pasted names refer to.

        Like "Create" in the drop-down of a many2one field: the record only
        gets its name, and the defaults of its model.

        Called when the pasted rows are added, for the values the user chose
        to create: nothing is created while the rows are only previewed.

        :return: ``{"created": {text: [id, display_name]}, "errors": {text: message},
            "new": [ids]}`` keyed by the texts as given; ``new`` are the records
            created now (a text that matches a record exactly gets that record)
        """
        Model = self._cux_model(model)
        field = Model._fields.get(field_name)
        if not field or field.type != "many2one":
            raise UserError(self.env._("Records can only be created for a many2one field."))
        Comodel = self.env[field.comodel_name]
        if self._cux_creatable(Comodel) != "quick":
            raise UserError(self.env._(
                "A %s cannot be created from its name alone: create it from its form.",
                Comodel._description,
            ))
        domain = self._cux_match_domain(Model, field)
        # the defaults of the lines (their partner, their currency, ...) are
        # not those of the records created for them; the domain of the field
        # gives its own: a brand is created from a column of brands, as the
        # field of a form does with "default_type" in its context
        Comodel = Comodel.with_context({
            **{key: value for key, value in self.env.context.items() if not key.startswith("default_")},
            **self._cux_domain_defaults(Comodel, domain),
        })
        created, errors, new_ids = {}, {}, []
        # "办公椅" and "办公椅 " are the same record, created once
        done = {}
        for original in dict.fromkeys(texts or []):
            text = pp.squash(original)
            if not text:
                continue
            if text not in done:
                match, record, _candidates = self._cux_match_record(
                    Comodel._name, text, None, domain=domain,
                )
                if record and match == "exact":
                    done[text] = ("ok", [record.id, record.display_name])
                else:
                    try:
                        with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                            record_id, display_name = Comodel.name_create(text)
                            self.env.flush_all()
                        done[text] = ("ok", [record_id, display_name])
                        new_ids.append(record_id)
                    except (UserError, ValidationError, AccessError, ValueError, psycopg2.Error) as e:
                        done[text] = ("error", self._cux_error_message(e))
            kind, value = done[text]
            (created if kind == "ok" else errors)[original] = value
        return {"created": created, "errors": errors, "new": new_ids}

    @api.model
    def build_lines(self, model, parent, spec, rows):
        """Compute the values of new lines of a document.

        :param parent: ``{"relation_field": "order_id", "values": {...}}`` where
            ``values`` are the pending values of the document, as sent by the
            web client for an onchange (with its ``id`` when it is saved)
        :param spec: fields specification of the lines, as used by the client
        :param rows: one dict per line, ``{field: value}`` in write format
        :return: ``{"lines": [{"values": {...}, "warnings": [...], "error": ...}]}``
            where ``values`` can be given to the client as a CREATE command
        """
        Model = self._cux_model(model)
        relation_field = parent.get("relation_field")
        base = {}
        if relation_field:
            base[relation_field] = dict(parent.get("values") or {})
        spec = self._cux_clean_spec(Model, spec, rows)
        defaults = self._cux_defaults(Model, base, spec, keep={relation_field})
        lines = []
        for row in rows:
            line = self._cux_replay(Model, defaults, row, spec, keep={relation_field})
            if not line.get("error"):
                try:
                    line["values"] = self._cux_snapshot(Model, line.pop("write"), spec)
                except (UserError, ValidationError, AccessError) as e:
                    line = {"error": self._cux_error_message(e), "warnings": line["warnings"]}
            else:
                line.pop("write", None)
            lines.append(line)
        return {"lines": lines}

    @api.model
    def create_records(self, model, spec, rows):
        """Create records of a list view from pasted rows.

        :return: ``{"ids": [...], "errors": [{"index": i, "message": ...}]}``
            with ``index`` the position of the failed row in ``rows``
        """
        Model = self._cux_model(model)
        Model.check_access("create")
        spec = self._cux_clean_spec(Model, spec, rows)
        defaults = self._cux_defaults(Model, {}, spec)
        prepared, errors = [], []
        for index, row in enumerate(rows):
            line = self._cux_replay(Model, defaults, row, spec)
            if line.get("error"):
                errors.append({"index": index, "message": line["error"]})
                continue
            prepared.append((index, self._cux_create_vals(Model, line["write"])))
        ids = []
        create_errors = (UserError, ValidationError, AccessError, ValueError, psycopg2.Error)
        if prepared:
            try:
                # a refused row is reported to the user, not logged as a bad query
                with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                    ids = Model.create([vals for _i, vals in prepared]).ids
                    self.env.flush_all()
            except create_errors:
                # find out which rows fail, and create the others
                ids = []
                for index, vals in prepared:
                    try:
                        with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                            record = Model.create(vals)
                            self.env.flush_all()
                        ids.append(record.id)
                    except create_errors as e:
                        errors.append({"index": index, "message": self._cux_error_message(e)})
        errors.sort(key=lambda error: error["index"])
        return {"ids": ids, "errors": errors}

    @api.model
    def remember(self, model, context_key, partner_id, has_header, header, profile_kinds,
                 mapping, picks=None, sources=None):
        """Store the confirmed column layout and the records picked by hand.

        :param header: the header row (when ``has_header``)
        :param profile_kinds: one letter per column (n/d/t/e), used as layout
            key when there is no header
        :param picks: ``[{"field": ..., "text": ..., "res_id": ...}]``
        :param sources: how the field of each column was found; the titles of
            the columns the user changed ("user") or that were guessed from
            their content ("content") are learned for the next pastes
        """
        Model = self._cux_model(model)
        partner = self._cux_partner(partner_id)
        if has_header and header:
            signature = self._cux_signature(header, None)
            preview = " | ".join(pp.clean(cell) for cell in header)
        else:
            signature = "s:" + "".join(profile_kinds or [])
            preview = signature
        if any(mapping or []):
            # a column is only remembered as ignored when the user ignored it:
            # one left without field (its products were not found, ...) is
            # guessed again next time
            sources = sources or []
            stored = [
                fname or (False if col < len(sources) and sources[col] == "user" else None)
                for col, fname in enumerate(mapping)
            ]
            # the memory is shared and only written here (users may only read
            # it): what is stored is checked first
            stored = [fname if not fname or fname in Model._fields else None for fname in stored]
            self.env["cux.paste.layout"].sudo()._cux_remember(
                model, context_key, partner, signature, stored, bool(has_header), preview,
            )
        if has_header and header:
            Header = self.env["cux.paste.header"].sudo()
            for col, source in enumerate(sources or []):
                if col >= len(header) or col >= len(mapping) or pp.is_empty(header[col]):
                    continue
                fname = mapping[col] or False
                if fname and fname not in Model._fields:
                    continue
                if source == "user" or (source == "content" and fname):
                    # a title only guessed from the content is learned for
                    # this partner; for everyone, only what a user chose
                    Header._cux_remember(model, header[col], fname, partner,
                                         for_everyone=source == "user")
        Alias = self.env["cux.paste.alias"].sudo()
        for pick in picks or []:
            field = Model._fields.get(pick.get("field"))
            if not field or field.type not in ("many2one", "many2many") or not pick.get("res_id"):
                continue
            record = self.env[field.comodel_name].browse(int(pick["res_id"])).exists()
            if not record or not record.has_access("read"):
                continue
            for text in pp.split_many(pick["text"]) if field.type == "many2many" else [pick["text"]]:
                Alias._cux_remember(field.comodel_name, text, record.id, partner)
        return True

    # ------------------------------------------------------------------
    # Candidates and layout detection
    # ------------------------------------------------------------------

    def _cux_model(self, model):
        if model not in self.env:
            raise UserError(self.env._("Unknown model %s.", model))
        return self.env[model]

    @api.model
    def _cux_clean_rows(self, rows):
        cleaned = []
        for row in (rows or [])[:MAX_ROWS + 1]:
            cleaned.append([str(cell) if cell is not None else "" for cell in row[:MAX_COLUMNS]])
        return cleaned

    def _cux_partner(self, partner_id):
        if not partner_id:
            return None
        partner = self.env["res.partner"].browse(int(partner_id)).exists()
        return partner.commercial_partner_id if partner else None

    def _cux_lang(self):
        # an active language: English may be inactive (a database set up in
        # Chinese only) while it is still the language of the context
        return get_lang(self.env)

    def _cux_is_pastable(self, field):
        return (
            field is not None
            and field.type in SUPPORTED_TYPES
            and not field.readonly
            # search helpers ("search_account_id") hold no value
            and (field.store or field.inverse)
            and field.name not in EXCLUDED_FIELDS
            and not field.name.startswith(EXCLUDED_PREFIXES)
        )

    def _cux_candidates(self, Model, candidates, all_fields=False, exclude=None):
        """Fields a pasted column can be mapped to.

        :param candidates: the fields of the list, in their order, with the
            label shown in the list and whether the column is visible
        :param all_fields: add every other writable field of the model the
            user can access (custom fields included), after the list fields
        """
        exclude = set(exclude or ())
        cands = {}

        def add(fname, label, visible, in_list):
            field = Model._fields.get(fname)
            if fname in cands or fname in exclude or not self._cux_is_pastable(field):
                return
            cands[fname] = {
                "name": fname,
                "field": field,
                "type": field.type,
                "relation": _comodel(field),
                "label": label or field._description_string(self.env),
                # other names it is shown under ("产品变体")
                "aliases": [],
                "visible": visible,
                "in_list": in_list,
                "custom": bool(getattr(field, "manual", False)),
                "order": len(cands),
            }

        template = None
        for cand in candidates or []:
            field = Model._fields.get(cand.get("name"))
            if (field is not None and field.type == "many2one" and _comodel(field) == "product.template"
                    and not self._cux_is_pastable(field)):
                template = template or cand
                continue
            add(cand.get("name"), cand.get("label"), cand.get("visible", True), True)
        if template and template.get("label"):
            # the order lines show the product as "产品" (its template, which
            # is computed) and the field that takes it as "产品变体": show this
            # field under the name the user knows
            variant = next((c for c in cands.values() if c["relation"] == "product.product"), None)
            if variant:
                variant["aliases"].append(variant["label"])
                variant["label"] = template["label"]
                variant["visible"] = variant["visible"] or template.get("visible", True)
        if all_fields:
            # fields_get() leaves out the fields of groups the user is not in
            accessible = Model.fields_get(attributes=["string"])
            others = sorted(
                (fname for fname in accessible if fname not in cands),
                key=lambda fname: (accessible[fname].get("string") or fname).lower(),
            )
            for fname in others:
                add(fname, accessible[fname].get("string"), False, False)

        labels = self._cux_field_labels(Model._name)
        foreign = self._cux_po_labels(Model._name)
        model_words = MODEL_WORDS.get(Model._name, {})
        # lines of a document (order lines, journal items): their "name" is a
        # description, while the name of a product or a contact names it
        line_context = Model._name.endswith(".line") or any(
            c["in_list"] and c["type"] == "many2one"
            and c["relation"] in ("product.product", "product.template")
            for c in cands.values()
        )
        has_variant = any(c["relation"] == "product.product" for c in cands.values())
        for cand in cands.values():
            field = cand["field"]
            cand["model"] = Model._name
            cand["role"] = self._cux_role(cand, line_context)
            # the label in every installed language: a header in English is
            # recognized for a user working in Chinese, and the other way round
            own_terms = {
                pp.norm_header(cand["label"]),
                pp.norm_header(field._description_string(self.env)),
                pp.norm_header(field.string),
                pp.norm_header(cand["name"]),
                pp.norm_header(re.sub(r"^x_(studio_)?|_ids?$", "", cand["name"])),
                *(pp.norm_header(label) for label in cand["aliases"]),
                *(pp.norm_header(label) for label in labels.get(cand["name"], ())),
                *model_words.get(cand["name"], ()),
            }
            if not line_context and cand["name"] == (Model._rec_name or "name"):
                # "Contact", "产品": the name of the model names its records
                own_terms.update(pp.norm_header(label) for label in self._cux_model_labels(Model._name))
            cand["own_terms"] = {term for term in own_terms if term}
            # its label in the languages that are not installed: only an
            # identical header counts, never a partial one
            cand["foreign_terms"] = foreign.get(cand["name"], set()) - cand["own_terms"]
            cand["terms"] = cand["own_terms"] | ROLE_WORDS.get(cand["role"], set())
            priority = (4 if cand["visible"] else 2) if cand["in_list"] else 0
            if cand["relation"] == "product.product":
                priority += 3
            elif cand["relation"] == "product.template" and has_variant:
                priority -= 3
            if cand["name"] in CANONICAL_FIELDS.get(cand["role"], ()):
                priority += 1
            if cand["custom"]:
                # a custom field was created for this very data
                priority += 1
            cand["priority"] = priority
        return cands

    def _cux_field_labels(self, model_name):
        """Labels of the fields of a model in every language."""
        self.env.cr.execute(
            "SELECT name, field_description FROM ir_model_fields WHERE model = %s", [model_name],
        )
        return {
            name: [label for label in (descriptions or {}).values() if label]
            for name, descriptions in self.env.cr.fetchall()
        }

    def _cux_po_labels(self, model_name):
        """Labels of the fields of a model in the languages of
        FIELD_LABEL_LANGUAGES, read from the translation files of the modules
        that define the fields (whether these languages are installed or not).
        """
        self.env.cr.execute("""
            SELECT DISTINCT d.module
              FROM ir_model_data d
              JOIN ir_model_fields f ON f.id = d.res_id
             WHERE d.model = 'ir.model.fields' AND f.model = %s
        """, [model_name])
        modules = tuple(sorted(row[0] for row in self.env.cr.fetchall()))
        key = (model_name, modules)
        if key in _PO_LABELS:
            return _PO_LABELS[key]
        with _PO_LABELS_LOCK:
            if key in _PO_LABELS:
                return _PO_LABELS[key]
            prefix = "field_" + model_name.replace(".", "_") + "__"
            result = {}
            for module in modules:
                module_path = get_module_path(module, display_warning=False)
                if not module_path:
                    continue
                for code in FIELD_LABEL_LANGUAGES:
                    path = os.path.join(module_path, "i18n", f"{code}.po")
                    for xmlid, label in _read_po_field_labels(path, (prefix,)).items():
                        fname = xmlid.split(".", 1)[-1][len(prefix):]
                        folded = pp.norm_header(label)
                        if folded:
                            result.setdefault(fname, set()).add(folded)
            _PO_LABELS[key] = result
            return result

    def _cux_model_labels(self, model_name):
        self.env.cr.execute("SELECT name FROM ir_model WHERE model = %s", [model_name])
        row = self.env.cr.fetchone()
        return [label for label in ((row and row[0]) or {}).values() if label]

    def _cux_fields_info(self, cands):
        """The fields a column can be mapped to, as shown in the dialog."""
        return [
            {
                "name": cand["name"],
                "label": cand["label"],
                "type": cand["type"],
                "relation": cand["relation"],
                "group": ("list" if cand["visible"] else "hidden") if cand["in_list"] else "other",
                "custom": cand["custom"],
                "required": bool(cand["field"].required),
            }
            for cand in cands.values()
        ]

    def _cux_role(self, cand, line_context):
        name = cand["name"]
        if name == "name":
            return "description" if line_context else "name"
        if name == "label":
            return "description"

        def fits(role):
            # a product is the key of a line, not of a list of products
            # ("产品" is then the name), and only a many2one is such a key
            if role == "product":
                return line_context and cand["type"] == "many2one"
            if role == "date":
                return cand["type"] in ("date", "datetime")
            return True

        for role, pattern in ROLE_BY_NAME:
            if re.search(pattern, name) and fits(role):
                return role
        role = ROLE_BY_COMODEL.get(cand["relation"])
        # a link to the model itself (the company of a contact) is not what
        # "客户" means in the list of contacts
        if role and cand["type"] == "many2one" and cand["relation"] != cand.get("model") and fits(role):
            return role
        if cand["type"] in ("date", "datetime"):
            return "date"
        return False

    def _cux_header_keys(self, cell):
        """The header, and the header without what is in brackets ("单价(元)")."""
        key = pp.norm_header(cell)
        core = pp.norm_header(_BRACKETS_RE.sub("", pp.nfkc(cell)))
        return [k for k in dict.fromkeys((key, core)) if k]

    def _cux_header_score(self, cell, cand):
        """How well a header names a field.

        1.0: the label of the field itself (in any language) or its technical
        name; 0.95: a usual word for its kind of field; 0.6 to 0.9: one
        contains the other; 0.75 to 0.85: written almost the same ("物料编号"
        for "物料编码"). The header without its brackets counts a bit less.
        """
        best = 0.0
        for index, key in enumerate(self._cux_header_keys(cell)):
            factor = 1.0 if index == 0 else 0.97
            best = max(best, factor * self._cux_key_score(key, cand))
        return best

    def _cux_key_score(self, key, cand):
        if key in cand["own_terms"]:
            return 1.0
        if key in cand["foreign_terms"]:
            return 0.98
        if key in cand["terms"]:
            return 0.95
        excluded = ROLE_EXCLUDED_WORDS.get(cand["role"], ())
        if any(word in key for word in excluded):
            return 0.0
        # a field the list does not show must be named clearly: "Is a
        # Company" is not the company of the record
        min_cover, min_similar = (0.34, 0.75) if cand["in_list"] else (0.75, 0.85)
        best = 0.0
        for term in cand["terms"]:
            min_len = 2 if not term.isascii() else 3
            if len(term) < min_len or len(key) < min_len:
                continue
            ratio = min(len(term), len(key)) / max(len(term), len(key))
            # "含税单价" contains "单价": a more specific header is fine; a
            # short header inside a longer label is not ("单位" in "单位成本")
            if term in key or (key in term and len(key) >= 4):
                if ratio >= min_cover:
                    best = max(best, 0.6 + 0.3 * ratio)
            else:
                # a typo or a variant: "quantiy", "物料编号" for "物料编码". Short
                # Latin words look alike too easily ("acme" and "name")
                shortest = 5 if key.isascii() and term.isascii() else 3
                if min(len(key), len(term)) < shortest or abs(len(key) - len(term)) > 2:
                    continue
                similar = difflib.SequenceMatcher(None, key, term).ratio()
                if similar >= (max(min_similar, 0.8) if key.isascii() else min_similar):
                    best = max(best, 0.45 + 0.4 * similar)
        return best

    def _cux_header_scores(self, cell, cands):
        """Every field the header may name, best first."""
        scores = []
        for cand in cands.values():
            score = self._cux_header_score(cell, cand)
            if score >= SUGGESTION_THRESHOLD:
                scores.append((score, cand["priority"], -cand["order"], cand["name"]))
        return sorted(scores, reverse=True)

    def _cux_suggestions(self, cands, header_scores, profiles, mapping):
        """The fields proposed first in the drop-down of each column.

        The fields named by the header, then the columns of the list whose
        type fits the content of the column (numbers, dates or texts).
        """
        kind_types = {
            "n": NUMERIC_TYPES,
            "d": {"date", "datetime"},
            "t": {"many2one", "many2many", "char", "text", "html", "selection"},
            "e": set(),
        }
        result = []
        for col, profile in enumerate(profiles):
            names = [mapping[col]] if mapping[col] else []
            for _score, _priority, _order, fname in (header_scores[col] if header_scores else []):
                names.append(fname)
            types = kind_types.get(profile["kind"], set())
            names += [
                cand["name"]
                for cand in sorted(cands.values(), key=lambda c: (-c["priority"], c["order"]))
                if cand["in_list"] and cand["type"] in types
            ]
            result.append(list(dict.fromkeys(names))[:SUGGESTION_COUNT])
        return result

    def _cux_is_value(self, text, lang):
        """Whether a cell holds a number or a date, i.e. can't be a header."""
        try:
            pp.parse_number(text, lang.decimal_point, lang.thousands_sep)
            return True
        except ValueError:
            pass
        try:
            pp.parse_date(text, lang.date_format)
            return True
        except ValueError:
            return False

    def _cux_detect_header(self, rows, header_scores, lang):
        head = rows[0]
        filled = [col for col, cell in enumerate(head) if not pp.is_empty(cell)]
        if not filled or any(self._cux_is_value(head[col], lang) for col in filled):
            return False
        # only clear titles count: a product called "Desk lamp" must not turn
        # its row into a header because it looks like some label
        hits = sum(1 for col in filled if header_scores[col] and header_scores[col][0][0] >= 0.8)
        if hits and hits * 2 >= len(filled):
            return True
        if len(rows) < 2:
            return False
        # a text cell on top of a column of numbers is a column title
        for col in filled:
            column = [row[col] for row in rows[1:] if col < len(row)]
            stats = pp.profile_column(column, lang.decimal_point, lang.thousands_sep)
            if stats["count"] and stats["kind"] in ("n", "d"):
                return True
        return False

    def _cux_profiles(self, data_rows, ncols, lang):
        sample = data_rows[:50]
        return [
            pp.profile_column(
                [row[col] if col < len(row) else "" for row in sample],
                lang.decimal_point, lang.thousands_sep,
            )
            for col in range(ncols)
        ]

    def _cux_signature(self, header, profiles):
        if header is not None:
            return "h:" + "\x1f".join(pp.norm_header(cell) for cell in header)
        return "s:" + "".join(profile["kind"] for profile in profiles)

    def _cux_valid_mapping(self, mapping, ncols, cands):
        return (
            isinstance(mapping, list)
            and len(mapping) == ncols
            and all(not fname or fname in cands for fname in mapping)
        )

    def _cux_fits_content(self, cand, profile):
        """Whether the content of a column can go into a field: dates don't
        go into a number, nor texts into a number or a date."""
        kind = profile["kind"]
        if cand["type"] in NUMERIC_TYPES:
            return kind in ("n", "e")
        if cand["type"] in ("date", "datetime"):
            return kind in ("d", "n", "e")
        return True

    def _cux_assign_from_header(self, header_scores, cands, mapping, source, profiles):
        # a header that is only close to a label ("交货日期" for the lead time
        # "交货期") must also fit the content of its column
        pairs = sorted(
            (score, priority, order, col, fname)
            for col, scores in enumerate(header_scores)
            for score, priority, order, fname in scores
            if score >= 0.95 or self._cux_fits_content(cands[fname], profiles[col])
        )
        used, roles = set(), set()
        for score, _priority, _order, col, fname in reversed(pairs):
            role = cands[fname]["role"]
            if mapping[col] or fname in used:
                continue
            # "客户料号" next to "物料名称" is not a second product field: only
            # the exact label of a field may give a kind of field twice
            if score < 1.0 and role and role in roles:
                continue
            mapping[col] = fname
            source[col] = "header"
            used.add(fname)
            if role:
                roles.add(role)

    def _cux_assign_from_content(self, cands, data_rows, profiles, mapping, source, partner,
                                 has_header=False):
        ncols = len(mapping)

        def free_cols(kinds=None):
            return [
                col for col in range(ncols)
                if not mapping[col] and source[col] not in ("ignored", "picture")
                and (kinds is None or profiles[col]["kind"] in kinds)
            ]

        def free_cands(predicate):
            # one field per kind: once a column is the quantity, another
            # number is never guessed as a second quantity field
            # guessing from the content only picks the columns of the list:
            # the other fields are only proposed from their header
            used = set(mapping)
            roles = {cands[fname]["role"] for fname in used if fname and cands[fname]["role"]}
            return sorted(
                (c for c in cands.values()
                 if c["in_list"] and c["name"] not in used and c["role"] not in roles
                 and predicate(c)),
                key=lambda c: (-c["priority"], c["order"]),
            )

        def assign(col, fname):
            mapping[col] = fname
            source[col] = "content"

        # 1. columns of records (products, units, ...): try to find the values
        pairs = []
        for col in free_cols(("t", "n")):
            profile = profiles[col]
            if profile["kind"] == "n" and not (
                profile["integer_ratio"] == 1 and profile["avg_len"] >= 4
            ):
                continue
            values = []
            for row in data_rows:
                text = pp.clean(row[col]) if col < len(row) else ""
                if text and not pp.is_empty(text) and text not in values:
                    values.append(text)
                if len(values) >= SAMPLE_SIZE:
                    break
            if not values:
                continue
            for cand in free_cands(lambda c: c["type"] == "many2one"):
                # a text found in several records is half a hit: a word of a
                # description ("black") is in the names of several products
                weights = {"none": 0, "ambiguous": 0.5}
                hits = sum(
                    weights.get(self._cux_match_record(
                        cand["relation"], text, partner, quick=True,
                        domain=self._cux_cand_domain(cand),
                    )[0], 1)
                    for text in values
                )
                rate = hits / len(values)
                if rate >= 0.5:
                    pairs.append((rate, cand["priority"], -cand["order"], -col, col, cand["name"]))
        used = set(mapping)
        roles = {cands[fname]["role"] for fname in used if fname and cands[fname]["role"]}
        for *_key, col, fname in sorted(pairs, reverse=True):
            role = cands[fname]["role"]
            if not mapping[col] and fname not in used and not (role and role in roles):
                assign(col, fname)
                used.add(fname)
                if role:
                    roles.add(role)

        # lines of a document pasted without header, whose products are not
        # found (new products): of two texts or more, the first one names the
        # product, the others describe the line. A single text is a
        # description ("办公费"); with a header, its title decides.
        products = free_cands(lambda c: c["role"] == "product")
        texts = [col for col in free_cols(("t",)) if profiles[col]["avg_len"] <= 60]
        text_count = sum(1 for profile in profiles if profile["kind"] == "t")
        if not has_header and products and "product" not in roles and text_count >= 2 and texts:
            assign(texts[0], products[0]["name"])

        # 2. numbers: percentages are discounts; a column equal to the
        # product of two others is the line total, which is computed
        def numeric_cands(role):
            return free_cands(
                lambda c: c["role"] == role and c["type"] in ("integer", "float", "monetary")
            )

        for col in free_cols(("n",)):
            discounts = numeric_cands("discount")
            if profiles[col]["percent_ratio"] >= 0.8 and discounts:
                assign(col, discounts[0]["name"])
        numbers = free_cols(("n",))
        for x, y, z in itertools.permutations(numbers, 3):
            if x < y and self._cux_is_product_column(profiles, x, y, z):
                source[z] = "ignored"
                numbers = [x, y]
                break
        numbers = sorted(
            (col for col in numbers if not mapping[col] and source[col] != "ignored"),
            key=lambda col: (-profiles[col]["integer_ratio"], col),
        )
        for role in ("qty", "price"):
            targets = numeric_cands(role) or (numeric_cands("cost") if role == "price" else [])
            if numbers and targets:
                assign(numbers.pop(0), targets[0]["name"])

        # 3. dates
        dates = free_cols(("d",))
        for cand in free_cands(lambda c: c["type"] in ("date", "datetime")):
            if not dates:
                break
            assign(dates.pop(0), cand["name"])

        # 4. texts: the longest one describes the line; the first one names
        # the record of a list view (product, contact, ...)
        texts = free_cols(("t",))
        roles_done = {cands[fname]["role"] for fname in mapping if fname}
        for cand in free_cands(lambda c: c["role"] in ("description", "name")
                               and c["type"] in ("char", "text", "html")):
            if not texts:
                break
            if cand["role"] in roles_done:
                continue
            if cand["role"] == "description":
                col = max(texts, key=lambda col: profiles[col]["avg_len"])
            else:
                col = texts[0]
            if profiles[col]["avg_len"] >= 2:
                assign(col, cand["name"])
                texts.remove(col)
                roles_done.add(cand["role"])
        for col in range(ncols):
            if source[col] == "ignored":
                source[col] = False

    def _cux_is_product_column(self, profiles, x, y, z):
        checked = matched = 0
        for a, b, c in zip(profiles[x]["numbers"], profiles[y]["numbers"], profiles[z]["numbers"]):
            if a is None or b is None or c is None:
                continue
            checked += 1
            if abs(a * b - c) <= max(0.01, abs(c) * 0.01):
                matched += 1
        return checked and matched / checked >= 0.8

    # ------------------------------------------------------------------
    # Cell conversion
    # ------------------------------------------------------------------

    def _cux_required_fields(self, Model, cands, mapping):
        """Mapped fields that a row cannot do without.

        A required field with a default or computed value (the quantity and
        the unit price of a line) falls back on it, so it does not count.
        The product is the key of an order line, but not of an accounting
        entry (a line of an invoice or of a journal entry may have none).
        """
        accounting = "account_id" in Model._fields
        required = set()
        for fname in mapping:
            if not fname:
                continue
            cand = cands[fname]
            field = cand["field"]
            if cand["type"] == "many2one" and cand["role"] == "product":
                if not accounting:
                    required.add(fname)
            elif field.required and not field.compute and field.default is None:
                required.add(fname)
        return required

    def _cux_row_status(self, cells, mapping, required, cands, row):
        # a total row is one whatever its columns are mapped to: its "合计" and
        # its amount often sit in columns that are ignored
        first_text = next((cell for cell in row if not pp.is_empty(cell)), "")
        if pp.looks_like_total(first_text):
            return {
                "status": "total",
                "cells": {str(col): cell for col, cell in cells.items()},
                "message": self.env._("Looks like a total row: it is not added."),
            }
        if not cells:
            return {"status": "empty", "cells": {}, "message": ""}
        status, messages = "ok", []
        for col, fname in enumerate(mapping):
            if not fname:
                continue
            cell = cells.get(col)
            if cell is None:
                if fname in required:
                    status = "error"
                    messages.append(self.env._("%s is missing.", cands[fname]["label"]))
            elif cell["value"] is None:
                # a content that cannot be read is never dropped silently
                status = "error"
        if status == "ok" and any(cell["status"] != "ok" for cell in cells.values()):
            status = "warning"
        return {
            "status": status,
            "cells": {str(col): cell for col, cell in cells.items()},
            "message": " ".join(messages),
        }

    def _cux_number(self, text, lang):
        if pp.is_empty(text):
            return None
        try:
            return pp.parse_number(text, lang.decimal_point, lang.thousands_sep)[0]
        except ValueError:
            return None

    def _cux_creatable(self, Comodel):
        """How a missing record of a model can be created from the dialog."""
        if Comodel._abstract or Comodel._transient or not Comodel.has_access("create"):
            return False
        if Comodel._name in NO_QUICK_CREATE or Comodel._name.startswith("ir."):
            return "form"
        return "quick"

    def _cux_cell(self, status, value, display, message="", candidates=None, match=False):
        return {
            "status": status,
            "value": value,
            "display": display,
            "message": message,
            "candidates": candidates or [],
            "match": match,
        }

    def _cux_parse_cell(self, cand, text, partner, lang):
        field = cand["field"]
        ftype = cand["type"]
        raw = text.strip()
        if pp.picture_id(raw):
            return self._cux_cell(
                "error", None, raw,
                self.env._("This cell holds a picture of the spreadsheet: only its number "
                           "is copied, it cannot be pasted here."),
            )
        try:
            if ftype == "char":
                # stored as typed: full-width brackets and digits are kept
                value = pp.squash(raw)
                if field.size:
                    value = value[:field.size]
                return self._cux_cell("ok", value, value)
            if ftype == "text":
                return self._cux_cell("ok", raw, raw)
            if ftype == "html":
                return self._cux_cell("ok", str(plaintext2html(raw)), raw)
            if ftype in ("integer", "float", "monetary"):
                number, _percent, _rest = pp.parse_number(raw, lang.decimal_point, lang.thousands_sep)
                if ftype == "integer":
                    if not float(number).is_integer():
                        # "10.5" into a whole number: never rounded silently
                        return self._cux_cell("error", None, raw, self.env._(
                            "“%s” is not a whole number.", raw,
                        ))
                    number = int(number)
                return self._cux_cell("ok", number, raw)
            if ftype == "boolean":
                value = pp.parse_bool(raw)
                return self._cux_cell("ok", value, "✓" if value else "✗")
            if ftype == "date":
                day = pp.parse_date(raw, lang.date_format)
                return self._cux_cell("ok", fields.Date.to_string(day), day.strftime(lang.date_format))
            if ftype == "datetime":
                moment = pp.parse_datetime(raw, lang.date_format, lang.time_format)
                tz = pytz.timezone(self.env.context.get("tz") or self.env.user.tz or "UTC")
                utc = tz.localize(moment).astimezone(pytz.UTC).replace(tzinfo=None)
                return self._cux_cell(
                    "ok", fields.Datetime.to_string(utc),
                    moment.strftime(f"{lang.date_format} {lang.time_format}"),
                )
            if ftype == "selection":
                return self._cux_parse_selection(cand, raw)
            if ftype == "many2one":
                return self._cux_parse_many2one(cand, raw, partner)
            if ftype == "many2many":
                return self._cux_parse_many2many(cand, raw, partner)
        except ValueError:
            kind = {
                "integer": self.env._("a number"), "float": self.env._("a number"),
                "monetary": self.env._("an amount"), "boolean": self.env._("yes or no"),
                "date": self.env._("a date"), "datetime": self.env._("a date and time"),
            }.get(ftype, self.env._("a value"))
            return self._cux_cell(
                "error", None, raw,
                self.env._("Cannot read “%(text)s” as %(kind)s.", text=raw, kind=kind),
            )
        return self._cux_cell("error", None, raw, self.env._("This kind of field is not supported."))

    def _cux_parse_selection(self, cand, text):
        Model = self.env[cand["field"].model_name]
        selection = Model.fields_get([cand["name"]], ["selection"])[cand["name"]].get("selection") or []
        key = pp.norm_header(text)
        for value, label in selection:
            if key in (pp.norm_header(value), pp.norm_header(label)):
                return self._cux_cell("ok", value, label)
        return self._cux_cell(
            "error", None, text,
            self.env._("“%(text)s” is not a valid choice: %(choices)s.", text=text,
                       choices=", ".join(label for _value, label in selection)),
        )

    def _cux_cand_domain(self, cand):
        if "domain" not in cand:
            cand["domain"] = self._cux_match_domain(self.env[cand["field"].model_name], cand["field"])
        return cand["domain"]

    def _cux_company(self):
        """The company of the document the rows are pasted into (sent by the
        dialog), when the user may work in it; else the current company."""
        company_id = self.env.context.get("cux_paste_company_id")
        if isinstance(company_id, int) and company_id in self.env.user.company_ids.ids:
            return self.env["res.company"].browse(company_id)
        return self.env.company

    def _cux_match_domain(self, Model, field):
        """Records a pasted name may refer to for a field of a model.

        The records the domain of the field accepts (the brands for a field
        of brands), of the current company, the taxes of the right kind
        (sales taxes on a sales order or a customer invoice, purchase taxes
        on a purchase order or a vendor bill), the products that can be sold
        or purchased.
        """
        comodel_name = _comodel(field)
        if not comodel_name or comodel_name not in self.env:
            return Domain.TRUE
        Comodel = self.env[comodel_name]
        # the records the field accepts: a column of brands does not match
        # a manufacturer of the same name
        domain = field.get_comodel_domain(Model) if hasattr(field, "get_comodel_domain") else Domain.TRUE
        if "company_id" in Comodel._fields or "company_ids" in Comodel._fields:
            domain &= Domain(Comodel._check_company_domain(self._cux_company()))
        kind = self._cux_document_kind(Model)
        if comodel_name == "account.tax" and kind:
            domain &= Domain("type_tax_use", "=", kind)
        elif comodel_name in ("product.product", "product.template") and kind:
            flag = "sale_ok" if kind == "sale" else "purchase_ok"
            if flag in Comodel._fields and Model._name != "account.move.line":
                domain &= Domain(flag, "=", True)
        return domain

    def _cux_domain_defaults(self, Comodel, domain):
        """The values a new record needs to be in a domain, as context defaults.

        Only the conditions that the domain requires on their own and that
        give one value: ``("type", "=", "brand")`` gives ``default_type``,
        an alternative ("|") or a condition on another model gives nothing.
        """
        conditions, defaults = [domain], {}
        while conditions:
            condition = conditions.pop()
            if isinstance(condition, DomainAnd):
                conditions.extend(condition.children)
            elif (
                isinstance(condition, DomainCondition)
                and condition.operator == "="
                and condition.field_expr in Comodel._fields
                and isinstance(condition.value, (str, int, float, bool))
            ):
                defaults[f"default_{condition.field_expr}"] = condition.value
        return defaults

    def _cux_document_kind(self, Model):
        """"sale" or "purchase" for the lines of a sales or purchase document."""
        if Model._name.startswith("sale."):
            return "sale"
        if Model._name.startswith("purchase."):
            return "purchase"
        if Model._name == "account.move.line":
            move_type = self.env.context.get("default_move_type") or ""
            if move_type.startswith("out_"):
                return "sale"
            if move_type.startswith("in_"):
                return "purchase"
        return False

    def _cux_parse_many2one(self, cand, text, partner):
        match, record, candidates = self._cux_match_record(
            cand["relation"], text, partner, domain=self._cux_cand_domain(cand),
        )
        if record:
            status = "warning" if match == "fuzzy" else "ok"
            message = self.env._("Closest match for “%s”.", text) if match == "fuzzy" else ""
            return self._cux_cell(status, record.id, record.display_name, message, match=match)
        if candidates:
            message = self.env._("Several records match “%s”: pick one.", text)
        else:
            message = self.env._("Nothing matches “%s”.", text)
        return self._cux_cell("error", None, text, message, candidates=candidates, match=match)

    def _cux_parse_many2many(self, cand, text, partner):
        ids, names, missing = [], [], []
        status = "ok"
        for part in pp.split_many(text):
            match, record, _candidates = self._cux_match_record(
                cand["relation"], part, partner, domain=self._cux_cand_domain(cand),
            )
            if record:
                ids.append(record.id)
                names.append(record.display_name)
                if match == "fuzzy":
                    status = "warning"
            else:
                missing.append(part)
        if missing:
            return self._cux_cell(
                "error", None, text, self.env._("Not found: %s", ", ".join(missing)),
            )
        return self._cux_cell(status, [[6, 0, ids]], ", ".join(names))

    def _cux_identifier_fields(self, Comodel):
        names = []
        # "name" too: the record name may be a computed path ("All / Goods")
        # while its own name is translated ("实物")
        candidates = list(IDENTIFIER_FIELDS) + [Comodel._rec_name or "name", "name"]
        candidates += [f for f in (getattr(Comodel, "_rec_names_search", None) or []) if "." not in f]
        for fname in candidates:
            field = Comodel._fields.get(fname)
            # inherited fields (the name of a product variant) and fields
            # computed in SQL (the code of an account) are searchable although
            # they are not stored on the model
            searchable = field and (
                field.store or field.inherited
                or getattr(field, "search", None) or getattr(field, "compute_sql", None)
            )
            if fname and searchable and field.type == "char" and fname not in names:
                names.append(fname)
        return names

    def _cux_loose(self, text):
        """Key to compare names whatever their spaces, case and punctuation."""
        return re.sub(r"[\W_]+", "", pp.nfkc(text)).lower()

    def _cux_tokens(self, text):
        """Words of a name: "台灯LED" is "台灯" and "LED"."""
        tokens = re.findall(r"[0-9A-Za-z]+|[^\W\d_a-zA-Z]+", pp.nfkc(text))
        return [token for token in tokens if len(token) >= 2 or not token.isascii()]

    def _cux_similarity(self, text, name):
        key = self._cux_loose(text)
        best = 0.0
        for variant in (name, re.sub(r"^\[[^\]]*\]\s*", "", name)):
            best = max(best, difflib.SequenceMatcher(None, key, self._cux_loose(variant)).ratio())
        return best

    def _cux_match_record(self, comodel_name, text, partner, quick=False, domain=None):
        """Find the record a pasted text refers to.

        In order: what a user picked before for this text; an identifier
        (internal reference, barcode, code) or the exact name, also as
        "[code] name" or "code name"; the usual names of the units of
        measure; the rate of a tax; the code or name a vendor uses for a
        product; then the records whose name contains the text or all its
        words, the one written the same way apart from spaces and
        punctuation being the match.

        :return: ``(match, record, candidates)`` with ``match`` one of
            ``alias`` (learned before), ``exact`` (identifier or name),
            ``fuzzy`` (single partial match), ``ambiguous`` or ``none``
        """
        # the text as pasted first ("文件柜（三门）" is stored with its full-width
        # brackets), then with full-width characters normalized ("ＸＬ－１００１")
        variants = list(dict.fromkeys(
            v for v in (pp.squash(text), pp.clean(text), pp.to_simplified(pp.clean(text))) if v
        ))
        if not variants or comodel_name not in self.env:
            return "none", None, []
        Comodel = self.env[comodel_name]
        domain = Domain.TRUE if domain is None else domain
        limit = 3 if quick else 20
        try:
            record = self.env["cux.paste.alias"]._cux_lookup(comodel_name, variants[0], partner)
            # what was learned must still fit the document: its company, the
            # kind of its taxes, products that can be sold (or purchased)
            if record and Comodel.search_count(Domain("id", "=", record.id) & domain, limit=1):
                return "alias", record, []
            terms = []
            for variant in variants:
                bracket = re.match(r"^\[([^\]]+)\]\s*(.*)$", variant)
                terms += [bracket.group(1).strip(), bracket.group(2).strip()] if bracket else [variant]
            for variant in variants:
                # "1001 库存现金", "6602.01 办公费": a code followed by a name
                coded = re.match(r"^([0-9A-Za-z][0-9A-Za-z.\-/]*)\s+\S", variant)
                # not "2 Door Cabinet" or "10 Pack": a bare short number is
                # part of the name, not a code
                code = coded.group(1) if coded else ""
                if re.search(r"\d", code) and (len(code) >= 3 or not code.isdigit()):
                    terms.append(code)
            for term in dict.fromkeys(term for term in terms if term):
                for fname in self._cux_identifier_fields(Comodel):
                    records = Comodel.search(
                        Domain(fname, "=ilike", _escape_like(term)) & domain, limit=CANDIDATE_LIMIT,
                    )
                    if len(records) == 1:
                        return "exact", records, []
                    if len(records) > 1:
                        return "ambiguous", None, [[r.id, r.display_name] for r in records]
            if comodel_name == "uom.uom":
                # "个", "pcs", "公斤" are the usual names of the standard units
                xmlid = UNIT_WORDS.get(variants[-1].lower()) or UNIT_WORDS.get(pp.fold(text))
                unit = xmlid and self.env.ref(xmlid, raise_if_not_found=False)
                if unit and unit.active:
                    return "exact", unit, []
            if comodel_name == "account.tax":
                records = self._cux_match_tax_rate(Comodel, variants[-1], domain)
                if len(records) == 1:
                    return "exact", records, []
                if len(records) > 1:
                    return "ambiguous", None, [[r.id, r.display_name] for r in records]
            if partner and comodel_name in ("product.product", "product.template"):
                records = self._cux_match_vendor_code(Comodel, variants, partner, domain)
                if len(records) == 1:
                    return "exact", records, []
            found = []
            for variant in variants:
                found = Comodel.name_search(variant, domain=domain, limit=limit)
                if found:
                    break
            tokens = self._cux_tokens(variants[-1])
            if not found and tokens:
                # every word of the text, in any order and whatever the spaces
                words = Domain.AND([Domain("display_name", "ilike", token) for token in tokens])
                found = [
                    (record.id, record.display_name)
                    for record in Comodel.search(words & domain, limit=limit)
                ]
        except AccessError:
            return "none", None, []
        if not found:
            return "none", None, []
        found = sorted(found, key=lambda pair: -self._cux_similarity(variants[-1], pair[1]))
        same = [pair for pair in found if self._cux_similarity(variants[-1], pair[1]) == 1.0]
        if len(same) == 1:
            return "exact", Comodel.browse(same[0][0]), []
        if len(found) == 1:
            return "fuzzy", Comodel.browse(found[0][0]), []
        return "ambiguous", None, [list(pair) for pair in found[:CANDIDATE_LIMIT]]

    def _cux_match_tax_rate(self, Comodel, text, domain):
        """Taxes by their rate: "13%", "13", "0.13"."""
        try:
            rate, is_percent, rest = pp.parse_number(text)
        except ValueError:
            return Comodel.browse()
        if rest:
            return Comodel.browse()
        if not is_percent and 0 < abs(rate) < 1:
            rate *= 100
        return Comodel.search(
            Domain("amount", "=", rate) & Domain("amount_type", "=", "percent") & domain,
            limit=CANDIDATE_LIMIT,
        )

    def _cux_match_vendor_code(self, Comodel, variants, partner, domain=Domain.TRUE):
        """Products by the code or name their vendor uses (vendor pricelists)."""
        if "product.supplierinfo" not in self.env:
            return Comodel.browse()
        Info = self.env["product.supplierinfo"]
        if not Info.has_access("read"):
            return Comodel.browse()
        names = Domain.OR([
            Domain(fname, "=ilike", _escape_like(variant))
            for variant in variants for fname in ("product_code", "product_name")
        ])
        infos = Info.search(
            Domain("partner_id", "child_of", partner.id) & names
            & Domain(Info._check_company_domain(self._cux_company())),
            limit=CANDIDATE_LIMIT,
        )
        if Comodel._name == "product.template":
            return infos.product_tmpl_id.filtered_domain(domain)
        # a price of the template is for all its variants: it only names one
        # when the template has a single variant
        variants = infos.product_id | infos.filtered(lambda info: not info.product_id).product_tmpl_id.product_variant_ids
        return variants.filtered_domain(domain)

    # ------------------------------------------------------------------
    # Replay through onchange
    # ------------------------------------------------------------------

    def _cux_clean_spec(self, Model, spec, rows=()):
        """The fields specification of the list, with the pasted fields the
        list does not show (custom fields, fields of the form view)."""
        spec = {fname: sub for fname, sub in (spec or {}).items() if fname in Model._fields}
        for fname in {fname for row in rows for fname in row}:
            field = Model._fields.get(fname)
            if fname in spec or not self._cux_is_pastable(field):
                continue
            relational = field.type in ("many2one", "many2many")
            spec[fname] = {"fields": {"display_name": {}}} if relational else {}
        return spec

    def _cux_defaults(self, Model, base, spec, keep=()):
        """Values of a new record, as the form gets them before typing."""
        result = Model.onchange(copy.deepcopy(base), [], spec)
        values = copy.deepcopy(base)
        self._cux_merge(Model, values, result.get("value") or {}, keep)
        return values

    def _cux_replay(self, Model, defaults, row, spec, keep=()):
        """Set the pasted values one field at a time, as a user would type them.

        Each value goes through its own ``onchange`` so that the onchange
        methods of a field (resetting the unit price when the product changes,
        ...) run before the next pasted value is set, and can't overwrite it.
        """
        values = copy.deepcopy(defaults)
        warnings = []
        missing = self._cux_missing_records(Model, row)
        if missing:
            return {"error": missing, "warnings": warnings}
        try:
            row = self._cux_adapt_row(Model, dict(row), warnings)
            for fname in self._cux_order_fields(Model, list(row)):
                values[fname] = row[fname]
                result = Model.onchange(copy.deepcopy(values), [fname], spec)
                self._cux_merge(Model, values, result.get("value") or {}, keep)
                warning = result.get("warning")
                if warning and warning.get("message") and warning["message"] not in warnings:
                    warnings.append(warning["message"])
        except (UserError, ValidationError, AccessError) as e:
            # what the failed row left in the cache must not make the next
            # rows fail too
            self.env.invalidate_all()
            return {"error": self._cux_error_message(e), "warnings": warnings}
        return {"write": values, "warnings": warnings}

    def _cux_missing_records(self, Model, row):
        """A message when a record the row refers to no longer exists (it was
        deleted after the paste was checked), else ``False``."""
        for fname, value in row.items():
            field = Model._fields.get(fname)
            if not field or field.type not in ("many2one", "many2many") or not value:
                continue
            ids = [value] if field.type == "many2one" else self._cux_m2m_ids(value)
            ids = [id_ for id_ in ids if isinstance(id_, int)]
            existing = self.env[field.comodel_name].browse(ids).exists()
            if len(existing) != len(set(ids)):
                return self.env._(
                    "The %(field)s of this row no longer exists: it may have been deleted. "
                    "Pick it again.",
                    field=field._description_string(self.env),
                )
        return False

    def _cux_adapt_row(self, Model, row, warnings):
        """Hook to adapt pasted values before the replay.

        A product template is turned into its variant when the record also
        has a ``product_id`` field: the lines of sales orders, invoices, ...
        are keyed on the variant, and the template field alone is only a
        helper of the product configurator.
        """
        variant_field = Model._fields.get("product_id")
        if not variant_field or _comodel(variant_field) != "product.product":
            return row
        for fname in list(row):
            field = Model._fields.get(fname)
            if field and field.type == "many2one" and _comodel(field) == "product.template":
                template = self.env["product.template"].browse(row.pop(fname)).exists()
                if template and not row.get("product_id"):
                    row["product_id"] = template.product_variant_id.id
                    if template.product_variant_count > 1:
                        warnings.append(self.env._(
                            "%(product)s has several variants: %(variant)s was used.",
                            product=template.display_name,
                            variant=template.product_variant_id.display_name,
                        ))
        return row

    def _cux_order_fields(self, Model, fnames):
        """Order fields so that a value is never overwritten by a later one.

        A field is set after the fields its value is computed from (the unit
        price after the product and the quantity), as a user fills the line.
        """
        fnames = [f for f in fnames if f in Model._fields]
        after = {fname: set() for fname in fnames}
        for fname in fnames:
            dependents = {
                field.name for field in self.pool.get_dependent_fields(Model._fields[fname])
                if field.model_name == Model._name
            }
            for other in fnames:
                if other != fname and other in dependents:
                    after[other].add(fname)

        def rank(fname):
            field = Model._fields[fname]
            cand = {"name": fname, "type": field.type, "relation": _comodel(field)}
            role = self._cux_role(cand, True)
            return (ROLE_RANK.get(role, TYPE_RANK.get(field.type, 5) + 10), fnames.index(fname))

        ordered, todo = [], sorted(fnames, key=rank)
        while todo:
            ready = [f for f in todo if not (after[f] - set(ordered))] or todo[:1]
            ordered.append(ready[0])
            todo.remove(ready[0])
        return ordered

    def _cux_merge(self, Model, values, changes, keep=()):
        """Apply onchange results (web_read format) to write-format values.

        ``keep`` are fields whose value must not be replaced: the document
        the line belongs to stays the dict of its pending values.
        """
        for fname, value in changes.items():
            field = Model._fields.get(fname)
            if not field or fname == "id" or fname in (keep or ()):
                continue
            if field.type == "many2one":
                values[fname] = value["id"] if isinstance(value, dict) else (value or False)
            elif field.type == "many2many":
                ids = self._cux_m2m_ids(values.get(fname))
                for command in value or []:
                    code = command[0]
                    if code == 4 and command[1] not in ids:
                        ids.append(command[1])
                    elif code in (2, 3) and command[1] in ids:
                        ids.remove(command[1])
                    elif code == 5:
                        ids = []
                    elif code == 6:
                        ids = list(command[2])
                values[fname] = [[6, 0, ids]]
            elif field.type in ("one2many", "binary", "properties", "properties_definition"):
                continue
            else:
                values[fname] = value

    def _cux_m2m_ids(self, value):
        ids = []
        for command in value or []:
            if isinstance(command, int):
                ids.append(command)
            elif command[0] == 6:
                ids = list(command[2])
            elif command[0] == 4:
                ids.append(command[1])
        return ids

    def _cux_snapshot(self, Model, values, spec):
        """Values of the new line in the format the client loads them."""
        record = Model.new(values)
        return RecordSnapshot(record, spec).diff({}, force=True)

    def _cux_create_vals(self, Model, values):
        vals = {}
        for fname, value in values.items():
            field = Model._fields.get(fname)
            if not field or fname == "id" or field.type == "one2many":
                continue
            if field.compute and field.readonly:
                continue
            vals[fname] = value
        return vals

    def _cux_error_message(self, error):
        return getattr(error, "args", [False])[0] or str(error)
