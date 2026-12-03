import os
import shutil
import tempfile
import time
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools.misc import file_open

from ..tools import converter, word_binary

FAKE_PDF = b"%PDF-1.4\n% cux_doc_preview test\n%%EOF\n"
CONVERTER = "odoo.addons.cux_doc_preview.tools.converter"


def sample(name):
    with file_open(f"cux_doc_preview/tests/files/{name}", "rb") as file:
        return file.read()


class PreviewCommon:

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # the messages are checked in English, whatever the language of the database
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.user = new_test_user(cls.env, "cux_word_preview_user", groups="base.group_user")
        cls.partner = cls.env["res.partner"].create({"name": "Word 预览测试客户"})

    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp(prefix="cux_doc_preview_test_")
        self.addCleanup(shutil.rmtree, folder, True)
        self.cache_dir = folder
        self.startPatcher(patch.object(
            self.registry["ir.attachment"], "_cux_preview_cache_dir", lambda self_: folder))

    def attach(self, name, raw):
        return self.env["ir.attachment"].create({
            "name": name,
            "raw": raw,
            "res_model": "res.partner",
            "res_id": self.partner.id,
        })

    def no_libreoffice(self):
        self.startPatcher(patch(f"{CONVERTER}.find_soffice", return_value=None))

    def fake_libreoffice(self, result=FAKE_PDF):
        """LibreOffice "installed": conversions return ``result`` (or raise it)."""
        self.startPatcher(patch(f"{CONVERTER}.find_soffice", return_value="soffice"))
        side_effect = result if isinstance(result, Exception) else None
        return self.startPatcher(patch(f"{CONVERTER}.convert_to_pdf", return_value=result,
                                       side_effect=side_effect))


@tagged("post_install", "-at_install")
class TestWordPreview(PreviewCommon, TransactionCase):

    def test_docx_quick_view(self):
        self.no_libreoffice()
        result = self.attach("合同.docx", sample("sample_cn.docx")).with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "docx")
        self.assertFalse(result["can_pdf"])

    def test_doc_text_without_libreoffice(self):
        self.no_libreoffice()
        result = self.attach("合同.doc", sample("sample_cn.doc")).with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "text")
        self.assertEqual(result["kind"], "doc")
        self.assertIn("LibreOffice", result["notice"])
        self.assertEqual(result["blocks"][0]["text"], "采购合同（测试样本）")

    def test_doc_pdf_with_libreoffice(self):
        convert = self.fake_libreoffice()
        attachment = self.attach("合同.doc", sample("sample_cn.doc")).with_user(self.user)
        result = attachment.cux_word_preview()
        self.assertEqual(result["type"], "pdf")
        path, checksum = attachment._cux_preview_pdf()
        # no query string: the PDF viewer of Odoo would not decode it
        self.assertEqual(result["url"], f"/cux_doc_preview/pdf/{attachment.id}/{checksum}")
        self.assertEqual(convert.call_count, 1)
        self.assertEqual(convert.call_args.args[2], ".doc")
        self.assertTrue(path.startswith(self.cache_dir))
        with open(path, "rb") as file:
            self.assertEqual(file.read(), FAKE_PDF)
        # the same content attached again is not converted again
        self.attach("副本.doc", sample("sample_cn.doc")).with_user(self.user).cux_word_preview()
        self.assertEqual(convert.call_count, 1)

    def test_docx_page_view(self):
        convert = self.fake_libreoffice()
        attachment = self.attach("合同.docx", sample("sample_cn.docx")).with_user(self.user)
        self.assertEqual(attachment.cux_word_preview()["type"], "docx")
        self.assertTrue(attachment.cux_word_preview()["can_pdf"])
        self.assertEqual(convert.call_count, 0)
        result = attachment.cux_word_preview(mode="pdf")
        self.assertEqual(result["type"], "pdf")
        self.assertEqual(result["kind"], "docx")
        self.assertEqual(convert.call_args.args[2], ".docx")

    def test_conversion_failure(self):
        self.fake_libreoffice(converter.ConversionError("boom"))
        with self.assertLogs("odoo.addons.cux_doc_preview.models.ir_attachment", level="WARNING"):
            result = self.attach("合同.doc", sample("sample_cn.doc")).with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "text")
        self.assertIn("only its text is shown", result["notice"])
        with self.assertLogs("odoo.addons.cux_doc_preview.models.ir_attachment", level="WARNING"):
            result = self.attach("合同.rtf.doc", sample("sample_cn.rtf")).with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "error")

    def test_rtf_named_doc(self):
        self.no_libreoffice()
        result = self.attach("合同.doc", sample("sample_cn.rtf")).with_user(self.user).cux_word_preview()
        self.assertEqual((result["type"], result["kind"]), ("error", "rtf"))
        self.assertIn("LibreOffice", result["message"])

    def test_web_page_named_doc(self):
        self.fake_libreoffice()
        result = self.attach("合同.doc", sample("sample_cn_html.doc")).with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "html")
        self.assertIn("采购合同", result["body"])
        self.assertFalse(result["can_pdf"])

    def test_encrypted_and_empty(self):
        self.no_libreoffice()
        with patch(f"{CONVERTER}.sniff", return_value="doc"), \
                patch.object(word_binary, "extract_doc", side_effect=word_binary.WordBinaryEncrypted("x")):
            result = self.attach("密码.doc", b"x").with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "error")
        self.assertIn("password", result["message"])
        empty = self.env["ir.attachment"].create({"name": "空.doc", "raw": b"", "res_model": "res.partner",
                                                  "res_id": self.partner.id})
        self.assertEqual(empty.with_user(self.user).cux_word_preview()["type"], "error")

    def test_too_big(self):
        self.no_libreoffice()
        self.env["ir.config_parameter"].set_int("cux_doc_preview.max_size_mb", 1)
        result = self.attach("大.doc", b"\0" * (1024 * 1024 + 1)).with_user(self.user).cux_word_preview()
        self.assertEqual(result["type"], "error")
        self.assertIn("1 MB", result["message"])

    def test_access(self):
        """The preview follows the access to the attachment."""
        self.no_libreoffice()
        private = self.env["ir.attachment"].with_user(self.user).create({
            "name": "私人.doc", "raw": sample("sample_cn.doc"),
        })
        other = new_test_user(self.env, "cux_word_preview_other", groups="base.group_user")
        with self.assertRaises(AccessError):
            private.with_user(other).cux_word_preview()
        self.assertEqual(private.with_user(self.user).cux_word_preview()["type"], "text")

    def test_cache_cleanup(self):
        old = os.path.join(self.cache_dir, "ab", "ab" + "0" * 38 + ".pdf")
        new = os.path.join(self.cache_dir, "cd", "cd" + "0" * 38 + ".pdf")
        for path in (old, new):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as file:
                file.write(FAKE_PDF)
        past = time.time() - 40 * 24 * 3600
        os.utime(old, (past, past))
        self.env["ir.attachment"]._gc_cux_doc_preview()
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))


@tagged("post_install", "-at_install")
class TestWordPreviewRoute(PreviewCommon, HttpCase):

    def test_pdf_route(self):
        self.fake_libreoffice()
        attachment = self.attach("合同.doc", sample("sample_cn.doc"))
        url = attachment.with_user(self.user).cux_word_preview()["url"]
        self.authenticate(self.user.login, self.user.login)
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/pdf")
        self.assertIn("inline", response.headers["Content-Disposition"])
        self.assertEqual(response.content, FAKE_PDF)

    def test_pdf_route_access(self):
        self.fake_libreoffice()
        private = self.env["ir.attachment"].with_user(self.user).create({
            "name": "私人.doc", "raw": sample("sample_cn.doc"),
        })
        other = new_test_user(self.env, "cux_word_preview_other2", groups="base.group_user")
        self.authenticate(other.login, other.login)
        response = self.url_open(f"/cux_doc_preview/pdf/{private.id}")
        self.assertEqual(response.status_code, 403)
        response = self.url_open("/cux_doc_preview/pdf/999999999")
        self.assertEqual(response.status_code, 404)
