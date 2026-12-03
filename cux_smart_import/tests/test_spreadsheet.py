from odoo.tests import BaseCase, tagged

from ..tools import spreadsheet as ss
from . import common, fixtures

HEADER = ["品名", "编码", "图片", "售价"]
TITLE = [["报价单"], ["客户：某某公司"], []]


@tagged("post_install", "-at_install")
class TestSpreadsheet(BaseCase):

    def setUp(self):
        super().setUp()
        self.red = fixtures.png((255, 0, 0))
        self.blue = fixtures.png((0, 0, 255))

    def assertPictures(self, book, sheet, expected, kind):
        """``expected``: {row index: png bytes}"""
        self.assertEqual(sorted(sheet.images), sorted(expected))
        for row, data in expected.items():
            refs = sheet.images[row]
            self.assertEqual(len(refs), 1)
            self.assertEqual(refs[0].kind, kind)
            self.assertEqual(refs[0].col, 2)
            self.assertEqual(book.image_data(refs[0]), data)

    def test_floating_pictures(self):
        rows = [HEADER, ["螺丝", "M8", "", 1.5], ["螺母", "M6", "", 0.3]]
        content = fixtures.floating_xlsx(rows, {"C5": self.red, "C6": self.blue}, TITLE)
        book = ss.read_file(content, "catalog.xlsx")
        sheet = book.sheets[0]
        self.assertEqual(sheet.name, "Products")
        self.assertEqual(sheet.rows[3], HEADER)
        self.assertEqual(sheet.rows[4], ["螺丝", "M8", "", "1.5"])
        self.assertPictures(book, sheet, {4: self.red, 5: self.blue}, "floating")

    def test_wps_pictures_in_cells(self):
        rows = [HEADER, ["螺丝", "M8", '=DISPIMG("ID_RED",1)', 1.5], ["螺母", "M6", '=DISPIMG("ID_BLUE",1)', 0.3]]
        content = fixtures.wps_xlsx(rows, {"ID_RED": self.red, "ID_BLUE": self.blue}, TITLE)
        book = ss.read_file(content, "catalog.xlsx")
        sheet = book.sheets[0]
        self.assertPictures(book, sheet, {4: self.red, 5: self.blue}, "wps")
        self.assertEqual(sheet.rows[4][2], "", "the formula of the picture is not a value")

    def test_excel365_pictures_in_cells(self):
        rows = [HEADER, ["螺丝", "M8", "x", 1.5], ["螺母", "M6", "x", 0.3]]
        content = fixtures.excel365_xlsx(rows, {"C5": self.red, "C6": self.blue}, TITLE)
        book = ss.read_file(content, "catalog.xlsx")
        sheet = book.sheets[0]
        self.assertPictures(book, sheet, {4: self.red, 5: self.blue}, "excel")
        self.assertEqual(sheet.rows[4][2], "", "#VALUE! is not a value")

    def test_header_row_below_titles(self):
        rows = [HEADER, ["螺丝", "M8", "", 1.5], ["螺母", "M6", "", 0.3]]
        book = ss.read_file(fixtures.floating_xlsx(rows, {}, TITLE), "catalog.xlsx")
        self.assertEqual(ss.guess_header_row(book.sheets[0].rows), 3)
        self.assertEqual(ss.guess_header_row([["a", "b"], ["1", "2"]]), 0)
        # numbers only: no header, the first row is data
        self.assertIsNone(ss.guess_header_row([["1", "2"], ["3", "4"]]))

    def test_csv(self):
        book = ss.read_file("品名;数量\n螺丝;10\n".encode("gb18030"), "lines.csv")
        self.assertEqual(book.sheets[0].rows, [["品名", "数量"], ["螺丝", "10"]])
        book = ss.read_file("﻿name,qty\nscrew,10\n".encode(), "lines.csv")
        self.assertEqual(book.sheets[0].rows, [["name", "qty"], ["screw", "10"]])

    def test_values_as_text(self):
        self.assertEqual(ss.format_value(0.1 + 0.2), "0.3")
        self.assertEqual(ss.format_value(3.0), "3")
        self.assertEqual(ss.format_value(0.13, "0%"), "13%")
        self.assertEqual(ss.format_value(True), "TRUE")
        self.assertEqual(ss.format_value(None), "")

    def test_pdf_table_with_borders(self):
        book = ss.read_file(common.sample("s03_customer_po_cn.pdf"), "po.pdf")
        self.assertEqual(book.kind, "pdf")
        rows = book.sheets[0].rows
        header = ["序号", "物料编码", "品名", "规格", "数量", "单位", "单价", "金额"]
        index = next(i for i, row in enumerate(rows) if row[:8] == header)
        self.assertEqual(rows[index + 1][:8], ["1", "FAS-M8-30", "六角螺栓", "M8×30 镀锌", "1,000", "个", "0.35", "350.00"])
        # the "label: value" pairs above the table stay apart
        self.assertTrue(any("客户：上海某某贸易有限公司" in row[0] and "订单号：PO-SH-20261122" in row[0] for row in rows))

    def test_pdf_table_without_borders_wrapped_cell(self):
        rows = ss.read_file(common.sample("s04_customer_po_en.pdf"), "po.pdf").sheets[0].rows
        header = ["#", "Item", "Description", "Qty", "Unit Price", "Amount"]
        index = next(i for i, row in enumerate(rows) if row[:6] == header)
        drill = rows[index + 1]
        self.assertEqual(drill[1], "TL-HD-01")
        self.assertEqual(
            drill[2], "Cordless drill 500W 220V with carrying case and two batteries, EU plug",
            "a description on two lines is one cell",
        )
        self.assertEqual(drill[3:6], ["10", "268.00", "2,680.00"])

    def test_pdf_two_pages(self):
        rows = ss.read_file(common.sample("s05_customer_po_multipage.pdf"), "po.pdf").sheets[0].rows
        numbers = [row[0] for row in rows if row[0].isdigit()]
        self.assertEqual(numbers, [str(n) for n in range(1, 61)], "every line of both pages, in order")

    def test_scanned_pdf(self):
        with self.assertRaises(ss.SpreadsheetError) as caught:
            ss.read_file(common.sample("s07_scanned.pdf"), "scan.pdf")
        self.assertEqual(caught.exception.code, "scanned")

    def test_word_table_with_pictures(self):
        book = ss.read_file(common.sample("p08_word_catalog.docx"), "catalog.docx")
        self.assertEqual(book.kind, "word")
        sheet = book.sheets[0]
        header = sheet.rows.index(["图片", "编码", "名称", "规格", "单价"])
        self.assertEqual(sheet.rows[header + 1][1:], ["FAS-M8-30", "六角螺栓", "M8×30 镀锌", "0.35"])
        self.assertEqual(sorted(sheet.images), [header + 1, header + 2, header + 3, header + 4])
        self.assertTrue(book.image_data(sheet.images[header + 1][0]).startswith(b"\x89PNG"))
        # a cell of two paragraphs is one cell
        quote = ss.read_file(common.sample("u03_vendor_quote.docx"), "quote.docx").sheets[0].rows
        self.assertIn(["1", "FAS-M8-30", "六角螺栓 M8×30 镀锌", "5000", "0.18", "900.00"], quote)

    def test_refused_files(self):
        for content, code in [
            (b"", "empty"),
            (b"\x89PNG not a spreadsheet", "unsupported"),
            (b"PK\x03\x04 broken zip", "damaged"),
        ]:
            with self.assertRaises(ss.SpreadsheetError) as caught:
                ss.read_file(content, "file.xlsx")
            self.assertEqual(caught.exception.code, code)
