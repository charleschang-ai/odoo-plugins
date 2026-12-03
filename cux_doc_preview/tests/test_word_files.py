import struct

from odoo.tests import BaseCase, tagged
from odoo.tools.misc import file_open

from ..tools import converter
from ..tools.word_binary import CompoundFile, WordBinaryEncrypted, WordBinaryError, extract_doc


def sample(name):
    with file_open(f"cux_doc_preview/tests/files/{name}", "rb") as file:
        return file.read()


@tagged("post_install", "-at_install")
class TestWordFiles(BaseCase):
    """Reading of the Word files without LibreOffice (samples made by WPS)."""

    def test_doc_text(self):
        blocks = extract_doc(sample("sample_cn.doc"))["blocks"]
        paragraphs = [block["text"] for block in blocks if block["type"] == "paragraph"]
        self.assertEqual(paragraphs[0], "采购合同（测试样本）")
        self.assertIn("甲方：上海某某贸易有限公司　乙方：深圳某某电子有限公司", paragraphs)
        # line break inside a paragraph
        self.assertIn("第一行文字\n同一段落的第二行", paragraphs)
        # hyperlink field: its result is kept, its code is not
        self.assertIn("以上价格含税。 示例链接", paragraphs)
        self.assertFalse(any("HYPERLINK" in text for text in paragraphs))
        self.assertEqual(paragraphs[-1], "第二页内容：交货条款。")
        types = [block["type"] for block in blocks]
        self.assertIn("page_break", types)
        self.assertLess(types.index("page_break"), len(types) - 1)

    def test_doc_table_with_empty_cells(self):
        """Rows end where Word says (table row marks), not at the first empty cell."""
        tables = [block for block in extract_doc(sample("sample_cn.doc"))["blocks"] if block["type"] == "table"]
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["rows"], [
            ["品名", "数量", "备注"],
            ["电阻 0603", "1000", ""],
            ["电容", "", ""],
        ])

    def test_doc_encrypted(self):
        data = bytearray(sample("sample_cn.doc"))
        cfb = CompoundFile(bytes(data))
        _name, _kind, start, size = next(e for e in cfb.entries if e[0] == "WordDocument")
        self.assertGreaterEqual(size, cfb.mini_cutoff)
        offset = (start + 1) * cfb.sector_size + 0x0A
        flags = struct.unpack_from("<H", data, offset)[0]
        struct.pack_into("<H", data, offset, flags | 0x0100)
        with self.assertRaises(WordBinaryEncrypted):
            extract_doc(bytes(data))

    def test_doc_not_word(self):
        with self.assertRaises(WordBinaryError):
            extract_doc(sample("sample_cn.rtf"))
        with self.assertRaises(WordBinaryError):
            extract_doc(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100)

    def test_sniff(self):
        self.assertEqual(converter.sniff(sample("sample_cn.docx")), "docx")
        self.assertEqual(converter.sniff(sample("sample_cn.doc")), "doc")
        self.assertEqual(converter.sniff(sample("sample_cn.rtf")), "rtf")
        self.assertEqual(converter.sniff(sample("sample_cn_html.doc")), "html")
        self.assertEqual(converter.sniff(b"MIME-Version: 1.0\r\nContent-Type: multipart/related"), "mht")
        self.assertEqual(converter.sniff(b"hello"), "unknown")

    def test_html_saved_as_doc(self):
        """A web page saved by WPS as .doc (GB2312) keeps its text and table."""
        page = converter.clean_html(sample("sample_cn_html.doc"))
        self.assertIn("采购合同", page["body"])
        self.assertIn("<table", page["body"])
        self.assertIn("<style", page["head"])
        self.assertNotIn("<meta", page["body"] + page["head"])

    def test_html_cleaned(self):
        raw = (
            '<html><head><meta charset="gb2312"><style>p { color: red; }</style>'
            "<script>alert(1)</script></head><body>"
            '<p onclick="steal()">中文段落</p>'
            '<a href="javascript:alert(2)">bad</a><a href="https://www.example.com/">good</a>'
            '<img src="http://tracker.example.com/x.png"><img src="data:image/png;base64,AAAA">'
            '<iframe src="https://www.example.com/"></iframe>'
            '<div style="background: url(http://tracker.example.com/y.png)">x</div>'
            "</body></html>"
        ).encode("gb2312")
        page = converter.clean_html(raw)
        everything = page["head"] + page["body"]
        self.assertIn("中文段落", page["body"])
        self.assertIn("color: red", page["head"])
        for forbidden in ("alert", "steal", "javascript:", "tracker.example.com", "<iframe", "<script"):
            self.assertNotIn(forbidden, everything)
        self.assertIn('href="https://www.example.com/"', page["body"])
        self.assertIn("data:image/png;base64,AAAA", page["body"])

    def test_find_soffice_configured_path_missing(self):
        with self.assertLogs("odoo.addons.cux_doc_preview.tools.converter", level="WARNING"):
            result = converter.find_soffice(r"Z:\nowhere\soffice.exe")
        self.assertNotEqual(result, r"Z:\nowhere\soffice.exe")
