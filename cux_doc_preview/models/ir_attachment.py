import hashlib
import logging
import os
import struct
import threading
import time

from odoo import _, api, models
from odoo.tools import config

from ..tools import converter, word_binary

_logger = logging.getLogger(__name__)

# converted PDFs not used for this many days are removed
CACHE_DAYS = 30
DEFAULT_MAX_SIZE_MB = 50
DEFAULT_TIMEOUT = 60


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    def cux_word_preview(self, mode=None):
        """What the Word preview shows for this attachment.

        * .docx: drawn in the browser (``type`` "docx"); with ``mode`` "pdf"
          and LibreOffice on the server, converted to PDF instead.
        * .doc, .rtf and other Word formats: converted to PDF by LibreOffice
          when it is installed; otherwise (or when the conversion fails) the
          text of a .doc file (``type`` "text").
        * web pages saved as .doc: their content without anything active
          (``type`` "html").

        :param str mode: "pdf" to get the page view of a .docx file
        :return: dict with ``type`` ("docx", "pdf", "html", "text" or
            "error"), ``kind`` (see :func:`converter.sniff`) and the data of
            the type (``url``, ``head``/``body``, ``blocks``, ``message``),
            ``can_pdf`` and ``notice`` (a warning to show above the preview)
        """
        self.ensure_one()
        self.check_access("read")
        raw = bytes(self.raw or b"")
        if not raw:
            return {"type": "error", "kind": "unknown", "message": _("This file is empty.")}
        params = self.env["ir.config_parameter"].sudo()
        max_size = params.get_int("cux_doc_preview.max_size_mb") or DEFAULT_MAX_SIZE_MB
        if len(raw) > max_size * 1024 * 1024:
            return {
                "type": "error",
                "kind": "unknown",
                "message": _("This file is too big for the preview (more than %(size)s MB): download it to "
                             "open it.", size=max_size),
            }
        kind = converter.sniff(raw)
        soffice = self._cux_soffice()
        result = {"kind": kind, "can_pdf": bool(soffice) and kind not in ("html",)}
        if kind == "docx" and mode != "pdf":
            return dict(result, type="docx")
        if kind == "html":
            return dict(result, type="html", **converter.clean_html(raw))
        failure = None
        if soffice:
            try:
                _path, checksum = self._cux_preview_pdf(raw, kind, soffice)
                return dict(result, type="pdf", url=f"/cux_doc_preview/pdf/{self.id}/{checksum}")
            except converter.ConversionError as error:
                _logger.warning("cux_doc_preview: conversion of attachment %s failed: %s", self.id, error)
                failure = str(error)
        if kind == "doc":
            try:
                text = word_binary.extract_doc(raw)
            except word_binary.WordBinaryEncrypted:
                return dict(result, type="error", message=_(
                    "This document is protected by a password: download it to open it."))
            except (ValueError, IndexError, struct.error) as error:
                _logger.info("cux_doc_preview: attachment %s is not readable: %s", self.id, error)
                return dict(result, type="error", message=_(
                    "This document could not be read for the preview: download it to open it."))
            if failure:
                notice = _("The document could not be laid out as in Word: only its text is shown "
                           "(no pictures, formatting, headers or footers).")
            else:
                notice = _("Only the text is shown: pictures, formatting, headers and footers are left "
                           "out. Install LibreOffice on the server to see the document as laid out in Word.")
            return dict(result, type="text", blocks=text["blocks"], truncated=text["truncated"],
                        notice=notice)
        if kind == "docx":
            return dict(result, type="error", message=_("The page view could not be made for this file."))
        if not soffice:
            return dict(result, type="error", message=_(
                "This file can only be shown when LibreOffice is installed on the server: download it "
                "to open it."))
        return dict(result, type="error", message=_(
            "This file could not be converted for the preview: download it to open it."))

    def _cux_soffice(self):
        configured = self.env["ir.config_parameter"].sudo().get_str("cux_doc_preview.soffice_path")
        return converter.find_soffice(configured or None)

    @api.model
    def _cux_preview_cache_dir(self):
        return os.path.join(config["data_dir"], "cux_doc_preview", self.env.cr.dbname)

    def _cux_preview_pdf(self, raw=None, kind=None, soffice=None):
        """PDF of the attachment for the preview, converted on first use and
        kept in the data directory (by content: the same file attached twice
        is converted once).

        :return: (path of the PDF, sha1 of the source)
        :raise converter.ConversionError: no LibreOffice or failed conversion
        """
        self.ensure_one()
        raw = bytes(self.raw or b"") if raw is None else raw
        checksum = hashlib.sha1(raw).hexdigest()
        path = os.path.join(self._cux_preview_cache_dir(), checksum[:2], checksum + ".pdf")
        if os.path.isfile(path):
            try:
                os.utime(path)
            except OSError:
                pass
            return path, checksum
        soffice = soffice or self._cux_soffice()
        if not soffice:
            raise converter.ConversionError("LibreOffice is not installed")
        kind = kind or converter.sniff(raw)
        suffix = converter.SUFFIXES.get(kind) or os.path.splitext(self.name or "")[1] or ".doc"
        timeout = (self.env["ir.config_parameter"].sudo().get_int("cux_doc_preview.timeout")
                   or DEFAULT_TIMEOUT)
        pdf = converter.convert_to_pdf(soffice, raw, suffix, timeout=timeout)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(temporary, "wb") as file:
            file.write(pdf)
        os.replace(temporary, path)
        return path, checksum

    @api.autovacuum
    def _gc_cux_doc_preview(self):
        """Remove the converted PDFs not used for a while."""
        folder = self._cux_preview_cache_dir()
        if not os.path.isdir(folder):
            return
        limit = time.time() - CACHE_DAYS * 24 * 3600
        for directory, _folders, files in os.walk(folder):
            for name in files:
                path = os.path.join(directory, name)
                try:
                    if os.path.getmtime(path) < limit:
                        os.remove(path)
                except OSError:
                    pass
