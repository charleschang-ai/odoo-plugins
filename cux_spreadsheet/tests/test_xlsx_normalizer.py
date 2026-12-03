import io
import re

import xlsxwriter

from odoo.tests import BaseCase, tagged

from odoo.addons.cux_spreadsheet.tools import xlsx_normalizer as xlsx

from .common import make_wps_xlsx, make_xlsx, rezip

SHEET = "xl/worksheets/sheet1.xml"


@tagged("post_install", "-at_install")
class TestXlsxNormalizer(BaseCase):

    def test_unzip_refuses_what_is_not_an_xlsx(self):
        with self.assertRaises(xlsx.XlsxFileError) as error:
            xlsx.unzip_xlsx(b"not a zip")
        self.assertEqual(error.exception.reason, "not_zip")
        no_types = rezip(make_xlsx(), {})
        no_types = no_types.replace(b"[Content_Types].xml", b"[Content_Typez].xml")
        with self.assertRaises(xlsx.XlsxFileError) as error:
            xlsx.unzip_xlsx(no_types)
        self.assertEqual(error.exception.reason, "corrupted")

    def test_unzip_keeps_xml_and_images(self):
        parts, images = xlsx.unzip_xlsx(make_xlsx(with_image=True))
        self.assertIn("[Content_Types].xml", parts)
        self.assertIn(SHEET, parts)
        self.assertEqual(list(images), ["xl/media/image1.png"])

    def test_absolute_targets_become_relative(self):
        text = ('<Relationships><Relationship Id="rId1" Target="/xl/worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Target="https://example.com" TargetMode="External"/></Relationships>')
        fixed, count = xlsx.fix_absolute_targets("xl/_rels/workbook.xml.rels", text)
        self.assertEqual(count, 1)
        self.assertIn('Target="worksheets/sheet1.xml"', fixed)
        self.assertIn('Target="https://example.com"', fixed)
        fixed, _count = xlsx.fix_absolute_targets(
            "xl/worksheets/_rels/sheet1.xml.rels", '<Relationship Id="rId1" Target="/xl/drawings/drawing1.xml"/>')
        self.assertIn('Target="../drawings/drawing1.xml"', fixed)

    def test_text_that_looks_like_a_number_stays_text(self):
        for text in ("0012193038", "330102199001011234", "5%", "1.5E3", "TRUE", "=1+1", "12,345"):
            self.assertEqual(xlsx.protect_text(text), ("'" + text, True), text)
        for text in ("螺丝M6", "2026-11-29", "A01", "'001", ""):
            self.assertFalse(xlsx.protect_text(text)[1], text)
        parts, _images = xlsx.unzip_xlsx(make_xlsx())
        sst, count = xlsx.protect_shared_strings(parts["xl/sharedStrings.xml"])
        self.assertEqual(count, 1)
        self.assertIn("<t>'0012193038</t>", sst)
        self.assertIn("<t>螺丝M6</t>", sst)

    def test_inline_strings_are_read(self):
        sheet = ('<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>义乌文具</t></is></c>'
                 '<c r="B1" s="2" t="inlineStr"><is><r><t>00</t></r><r><t>12</t></r></is></c>'
                 '<c r="C1" s="1"/></row></sheetData>')
        fixed, count = xlsx.fix_inline_strings(sheet)
        self.assertEqual(count, 2)
        self.assertIn('<c r="A1" t="str"><v>义乌文具</v></c>', fixed)
        self.assertIn('<c r="B1" s="2" t="str"><v>\'0012</v></c>', fixed)
        self.assertIn('<c r="C1" s="1"/>', fixed)

    def test_shared_formulas_keep_their_strings(self):
        sheet = ('<sheetData>'
                 '<row r="2"><c r="B2"><f t="shared" ref="B2:B4" si="0">IF(A2="A01","是A01","不是")</f><v>0</v></c>'
                 '<c r="D2"><f t="shared" ref="D2:D3" si="1">C2*2</f><v>0</v></c></row>'
                 '<row r="3"><c r="B3"><f t="shared" si="0"/><v>0</v></c><c r="D3"><f t="shared" si="1"/></c></row>'
                 '<row r="4"><c r="B4"><f t="shared" si="0"/><v>0</v></c></row>'
                 '</sheetData>')
        fixed, count = xlsx.expand_shared_formulas(sheet)
        self.assertEqual(count, 5)
        self.assertNotIn('t="shared"', fixed)
        self.assertIn('<f>IF(A3="A01","是A01","不是")</f>', fixed)
        self.assertIn('<f>IF(A4="A01","是A01","不是")</f>', fixed)
        self.assertIn("<f>C3*2</f>", fixed)

    def test_default_style_is_kept(self):
        styles = ('<styleSheet><fonts count="1"><font><sz val="11"/><name val="宋体"/></font></fonts>'
                  '<cellXfs count="2"><xf numFmtId="0" fontId="0" applyAlignment="1"><alignment vertical="center"/></xf>'
                  '<xf numFmtId="0" fontId="0"/></cellXfs></styleSheet>')
        styles, index = xlsx.default_style_copy(styles)
        self.assertEqual(index, 2)
        self.assertIn('<cellXfs count="3">', styles)
        self.assertEqual(styles.count('<alignment vertical="center"/>'), 2)
        sheet = ('<worksheet><cols><col min="1" max="1" width="9"/></cols><sheetData><row r="1">'
                 '<c r="A1" t="s"><v>0</v></c><c r="B1" s="0"/><c r="C1" s="1"><v>1</v></c>'
                 '</row></sheetData></worksheet>')
        sheet, count = xlsx.apply_default_style(sheet, index)
        self.assertEqual(count, 2)
        self.assertIn('<c r="A1" t="s" s="2">', sheet)
        self.assertIn('<c r="B1" s="2"/>', sheet)
        self.assertIn('<c r="C1" s="1">', sheet)
        plain = ('<styleSheet><fonts><font><sz val="10"/></font></fonts>'
                 '<cellXfs count="1"><xf numFmtId="0" fontId="0"/></cellXfs></styleSheet>')
        self.assertEqual(xlsx.default_style_copy(plain), (plain, None))

    def test_drawings_get_their_prefixes(self):
        drawing = ('<wsDr xmlns="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing">'
                   '<oneCellAnchor><from><col>1</col></from><pic><blipFill>'
                   '<a:blip xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:embed="rId1"/>'
                   '</blipFill></pic></oneCellAnchor></wsDr>')
        fixed, changed = xlsx.fix_drawing_prefixes(drawing)
        self.assertTrue(changed)
        self.assertIn("<xdr:wsDr", fixed)
        self.assertIn("<xdr:oneCellAnchor>", fixed)
        self.assertIn('r:embed="rId1"', fixed)
        self.assertEqual(xlsx.fix_drawing_prefixes(fixed), (fixed, False))

    def test_normalize_a_whole_file(self):
        parts, _images = xlsx.unzip_xlsx(make_xlsx())
        stats = xlsx.normalize_parts(parts)
        self.assertEqual(stats["protected_texts"], 1)
        self.assertGreater(stats["default_style_cells"], 0)
        self.assertRegex(parts[SHEET], r'<c r="A2" t="s" s="\d+">')

    def test_scan_unsupported(self):
        parts, _images = xlsx.unzip_xlsx(make_xlsx(with_comment=True))
        self.assertIn("comments", xlsx.scan_unsupported(parts))
        parts[SHEET] = parts[SHEET].replace("</sheetData>", '</sheetData><autoFilter ref="A1:C2"/>')
        parts[SHEET] += '<pageSetup orientation="landscape"/><sheetProtection sheet="1"/>'
        found = xlsx.scan_unsupported(parts)
        self.assertIn("auto_filter", found)
        self.assertIn("print_settings", found)
        self.assertIn("sheet_protection", found)
        parts, _images = xlsx.unzip_xlsx(make_xlsx())
        self.assertEqual(xlsx.scan_unsupported(parts), [])

    def test_wps_cell_pictures_become_sheet_pictures(self):
        parts, images = xlsx.unzip_xlsx(make_wps_xlsx())
        self.assertEqual(xlsx.scan_unsupported(parts), ["wps_cell_images"])
        stats = xlsx.normalize_parts(parts, images)
        self.assertEqual((stats["wps_cell_images"], stats["wps_cell_images_left"]), (1, 2))
        sheet = parts[SHEET]
        # the formula of B2 is gone, the cell keeps its place; C2 and D2 are left as they were
        self.assertRegex(sheet, r'<c r="B2"( s="\d+")?/>')
        self.assertIn("ID_MISSING", sheet)
        self.assertIn('<drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                      'r:id="rIdCuxDrawing1"/>', sheet)
        self.assertLess(sheet.index("<drawing "), sheet.index("</worksheet>"))
        self.assertIn('Target="../drawings/drawing1.xml"', parts["xl/worksheets/_rels/sheet1.xml.rels"])
        self.assertIn('PartName="/xl/drawings/drawing1.xml"', parts["[Content_Types].xml"])
        drawing = parts["xl/drawings/drawing1.xml"]
        self.assertEqual(drawing.count("<xdr:oneCellAnchor "), 1)
        self.assertIn("<xdr:col>1</xdr:col>", drawing)
        self.assertIn("<xdr:row>1</xdr:row>", drawing)
        self.assertIn('Target="../media/image1.png"', parts["xl/drawings/_rels/drawing1.xml.rels"])
        # the 200x100 px picture is shrunk to fit its cell (about 150x80 px), its ratio kept
        width, height = (int(v) // xlsx.EMU_PER_PIXEL for v in
                         re.search(r'<xdr:ext cx="(\d+)" cy="(\d+)"/>', drawing).groups())
        self.assertLess(width, 150)
        self.assertGreater(width, 100)
        self.assertAlmostEqual(width / height, 2, delta=0.05)

    def test_odd_picture_names_are_renamed(self):
        parts, images = xlsx.unzip_xlsx(make_wps_xlsx(media_name="wps1.png"))
        stats = xlsx.normalize_parts(parts, images)
        self.assertEqual(stats["renamed_images"], 1)
        self.assertEqual(list(images), ["xl/media/image_cux1.png"])
        self.assertIn('Target="media/image_cux1.png"', parts["xl/_rels/cellimages.xml.rels"])
        self.assertIn('Target="../media/image_cux1.png"', parts["xl/drawings/_rels/drawing1.xml.rels"])

    def test_chinese_text_in_number_formats(self):
        self.assertEqual(xlsx.quote_format_text("yyyy年m月d日"), 'yyyy"年"m"月"d"日"')
        self.assertEqual(xlsx.quote_format_text("¥#,##0.00"), '"¥"#,##0.00')
        self.assertEqual(xlsx.quote_format_text('#,##0.00" 元"'), '#,##0.00" 元"')
        self.assertEqual(xlsx.quote_format_text("[$-804]aaaa"), "[$-804]aaaa")
        styles = '<numFmts><numFmt numFmtId="164" formatCode="¥#,##0.00"/><numFmt numFmtId="165" formatCode="0.00"/></numFmts>'
        fixed, count = xlsx.quote_numfmts(styles)
        self.assertEqual(count, 1)
        self.assertIn('formatCode="&quot;¥&quot;#,##0.00"', fixed)
        self.assertEqual(xlsx.escape_format_text('yyyy"年"m月d日'), "yyyy\\年m\\月d\\日")

    def test_text_function_formats(self):
        fix = xlsx.quote_text_function_formats
        self.assertEqual(fix('TEXT(DATE(2026,11,29),"yyyy年m月d日")'), 'TEXT(DATE(2026,11,29),"yyyy\\年m\\月d\\日")')
        self.assertEqual(fix('IF(A1="a,b",TEXT(B1,"0.00元"),"")'), 'IF(A1="a,b",TEXT(B1,"0.00\\元"),"")')
        self.assertEqual(fix('TEXT(A1,"yyyy""年""")'), 'TEXT(A1,"yyyy\\年")')
        self.assertEqual(fix('TEXT(A1,B1)&"年"'), 'TEXT(A1,B1)&"年"')
        self.assertEqual(fix('CONTEXT(A1,"年")'), 'CONTEXT(A1,"年")')
        self.assertEqual(xlsx.excel_string_escapes('"say ""hi"""&""'), '"say \\"hi\\""&""')
        sheet = '<c r="A1"><f>TEXT(TODAY(),&quot;m月&quot;)</f><v>x</v></c><c r="A2"><f>A1&amp;""</f></c>'
        fixed, count = xlsx.fix_formula_strings(sheet)
        self.assertEqual(count, 1)
        self.assertIn('<f>TEXT(TODAY(),"m\\月")</f>', fixed)
        self.assertIn('<f>A1&amp;""</f>', fixed)

    def _openpyxl_parts(self, fill):
        import openpyxl  # noqa: PLC0415

        workbook = openpyxl.Workbook()
        fill(workbook.active)
        stream = io.BytesIO()
        workbook.save(stream)
        parts, _images = xlsx.unzip_xlsx(stream.getvalue())
        return parts

    def test_text_format_cells_keep_their_text(self):
        # o-spreadsheet keeps the content of text-format cells as it is: an
        # apostrophe added to keep "0012" as text would be shown there
        stream = io.BytesIO()
        workbook = xlsxwriter.Workbook(stream, {"in_memory": True})
        sheet = workbook.add_worksheet()
        text = workbook.add_format({"num_format": "@"})
        sheet.write_string("A1", "0012", text)
        sheet.write_string("A2", "0012")  # same shared string, general format
        sheet.write_string("A3", "螺丝M6", text)
        workbook.close()
        parts, _images = xlsx.unzip_xlsx(stream.getvalue())
        self.assertTrue(xlsx.text_styles(parts["xl/styles.xml"]))

        stats = xlsx.normalize_parts(parts)
        sheet = parts[SHEET]
        self.assertRegex(sheet, r'<c r="A1"[^>]* t="str"[^>]*><v>0012</v></c>')
        self.assertRegex(sheet, r'<c r="A2"[^>]* t="s"')
        self.assertIn("<t>'0012</t>", parts["xl/sharedStrings.xml"])
        self.assertRegex(sheet, r'<c r="A3"[^>]* t="s"')
        self.assertEqual(stats["text_format_cells"], 1)

        # inline strings (openpyxl writes them)
        inline = ('<sheetData><row r="1"><c r="A1" s="3" t="inlineStr"><is><t>0056</t></is></c>'
                  '<c r="B1" t="inlineStr"><is><t>0056</t></is></c></row></sheetData>')
        fixed, _count = xlsx.fix_inline_strings(inline, {"3"})
        self.assertIn('<c r="A1" s="3" t="str"><v>0056</v></c>', fixed)
        self.assertIn('<c r="B1" t="str"><v>\'0056</v></c>', fixed)

    def test_colors_are_opaque(self):
        from openpyxl.styles import Font, PatternFill  # noqa: PLC0415

        def fill(sheet):
            sheet["A1"] = "Title"
            sheet["A1"].font = Font(bold=True, color="1F4E79")
            sheet["A2"] = "Header"
            sheet["A2"].font = Font(color="FFFFFF")
            sheet["A2"].fill = PatternFill("solid", fgColor="2F75B5")

        parts = self._openpyxl_parts(fill)
        # openpyxl writes a transparent alpha, that Excel ignores
        self.assertIn('rgb="001F4E79"', parts["xl/styles.xml"])
        stats = xlsx.normalize_parts(parts)
        styles = parts["xl/styles.xml"]
        self.assertNotRegex(styles, r'rgb="(?!FF)[0-9A-Fa-f]{2}')
        for color in ("FF1F4E79", "FFFFFFFF", "FF2F75B5"):
            self.assertIn(f'rgb="{color}"', styles)
        self.assertGreaterEqual(stats["opaque_colors"], 3)
        self.assertEqual(xlsx.opaque_colors('<color rgb="FF112233"/><color theme="1"/>'),
                         ('<color rgb="FF112233"/><color theme="1"/>', 0))

    def test_fix_exported_files(self):
        files = [
            {"path": SHEET, "content": '<dataValidation allowBlank="1" errorStyle="" sqref="A1" type="list">'},
            {"path": "xl/sharedStrings.xml", "content": "<sst><si><t>'0012</t></si><si><t xml:space=\"preserve\">'5%</t></si></sst>"},
            {"path": "xl/media/image1.png", "imageSrc": "/web/image/1"},
        ]
        xlsx.fix_exported_files(files)
        self.assertNotIn("errorStyle", files[0]["content"])
        self.assertEqual(re.findall(r"<t[^>]*>([^<]*)</t>", files[1]["content"]), ["0012", "5%"])
        self.assertEqual(files[2], {"path": "xl/media/image1.png", "imageSrc": "/web/image/1"})
