import base64
import io
import json
import posixpath
import re
import zipfile

from lxml import etree
from PIL import Image

from odoo.tests import HttpCase, new_test_user, tagged

NS = {
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}
EMU_PX = 9525


def png(color, size=(600, 400)):
    """A picture as an image field is written: in base64."""
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def content(value):
    return value.content if value else b""


class Sheet:
    """The cells and pictures of the first sheet of an xlsx file."""

    def __init__(self, data):
        self.zip = zipfile.ZipFile(io.BytesIO(data))
        names = self.zip.namelist()
        strings = []
        if "xl/sharedStrings.xml" in names:
            root = etree.fromstring(self.zip.read("xl/sharedStrings.xml"))
            strings = ["".join(si.itertext()) for si in root.findall("s:si", NS)]
        sheet = etree.fromstring(self.zip.read("xl/worksheets/sheet1.xml"))
        self.cells, self.heights, self.widths = {}, {}, {}
        for col in sheet.iterfind(".//s:cols/s:col", NS):
            for index in range(int(col.get("min")) - 1, int(col.get("max"))):
                self.widths[index] = float(col.get("width"))
        for row in sheet.iterfind(".//s:sheetData/s:row", NS):
            if row.get("ht"):
                self.heights[int(row.get("r")) - 1] = float(row.get("ht"))
            for cell in row.iterfind("s:c", NS):
                value = cell.find("s:v", NS)
                if cell.get("t") == "inlineStr":  # the strings of a file written in constant memory
                    text = "".join(cell.find("s:is", NS).itertext())
                elif value is None:
                    continue
                else:
                    text = strings[int(value.text)] if cell.get("t") == "s" else value.text
                ref = re.match(r"([A-Z]+)(\d+)", cell.get("r"))
                col = sum((ord(c) - 64) * 26 ** i for i, c in enumerate(reversed(ref.group(1)))) - 1
                self.cells[int(ref.group(2)) - 1, col] = text
        self.pictures = {}  # (row, col) -> [(x offset, bytes, width px, height px)]
        if "xl/drawings/drawing1.xml" not in names:
            return
        rels = etree.fromstring(self.zip.read("xl/drawings/_rels/drawing1.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target") for rel in rels.findall("rel:Relationship", NS)}
        drawing = etree.fromstring(self.zip.read("xl/drawings/drawing1.xml"))
        for anchor in drawing.findall("xdr:twoCellAnchor", NS):
            start = anchor.find("xdr:from", NS)
            row, col = int(start.findtext("xdr:row", namespaces=NS)), int(start.findtext("xdr:col", namespaces=NS))
            offset = int(start.findtext("xdr:colOff", namespaces=NS))
            blip = anchor.find(".//a:blip", NS)
            path = posixpath.normpath(posixpath.join("xl/drawings", targets[blip.get(f"{{{NS['r']}}}embed")]))
            ext = anchor.find(".//a:xfrm/a:ext", NS)
            self.pictures.setdefault((row, col), []).append(
                (offset, self.zip.read(path), int(ext.get("cx")) / EMU_PX, int(ext.get("cy")) / EMU_PX),
            )
        for items in self.pictures.values():
            items.sort(key=lambda item: item[0])

    def images(self, row, col):
        return [item[1] for item in self.pictures.get((row, col), [])]


@tagged("post_install", "-at_install")
class TestExportImages(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env, login="cux_export_images", groups="base.group_user,base.group_allow_export,base.group_partner_manager",
        )
        Partner = cls.env["res.partner"]
        cls.red, cls.green, cls.blue = png((200, 0, 0)), png((0, 160, 0)), png((0, 0, 200))
        cls.company = Partner.create({"name": "CUX Export Company", "is_company": True, "image_1920": cls.red})
        cls.contacts = Partner.create([
            {"name": "CUX Export Contact A", "parent_id": cls.company.id, "image_1920": cls.green},
            {"name": "CUX Export Contact B", "parent_id": cls.company.id, "image_1920": cls.blue},
            {"name": "CUX Export Contact C", "parent_id": cls.company.id},
        ])

    def setUp(self):
        super().setUp()
        self.authenticate(self.user.login, self.user.login)

    def export(self, fields, ids, groupby=(), url="/web/export/xlsx"):
        labels = {"name": "Name", "image_1920": "Image", "child_ids/image_1920": "Contacts/Image",
                  "child_ids/name": "Contacts/Name"}
        response = self.url_open(url, data={
            "data": json.dumps({
                "model": "res.partner",
                "fields": [{"name": name, "label": labels.get(name, name), "type": "char"} for name in fields],
                "ids": ids,
                "domain": [],
                "groupby": list(groupby),
                "import_compat": False,
                "context": {},
            }),
            "csrf_token": self.csrf_token(),
        })
        self.assertEqual(response.status_code, 200, response.text[:500])
        return response.content

    def test_pictures_of_a_record_and_its_lines(self):
        sheet = Sheet(self.export(["name", "image_1920", "child_ids/image_1920"], self.company.ids))
        self.assertEqual(sheet.cells.get((1, 0)), "CUX Export Company")
        self.assertEqual(sheet.images(1, 1), [content(self.company.image_512)],
                         "the medium-sized copy kept by Odoo, not the original")
        self.assertEqual(sheet.images(1, 2), [content(self.contacts[0].image_512), content(self.contacts[1].image_512)],
                         "the pictures of the contacts side by side in the cell of the company")
        self.assertFalse([key for key in sheet.cells if key[0] > 1], "no row per contact")
        self.assertFalse([key for key in sheet.pictures if key[0] != 1])
        width, height = sheet.pictures[1, 1][0][2:]
        self.assertAlmostEqual(width, 80, delta=1, msg="a picture is 80 pixels in its cell")
        self.assertAlmostEqual(height, 80 * 400 / 600, delta=1)
        self.assertGreater(sheet.heights[1], 60, "the row is high enough for its pictures")
        self.assertGreater(sheet.widths[2], sheet.widths[1], "the cell of two pictures is wider")
        self.assertNotIn((1, 1), sheet.cells, "no base64 text in the cell of a picture")

    def test_other_fields_of_the_lines_keep_their_rows(self):
        sheet = Sheet(self.export(["name", "child_ids/name", "child_ids/image_1920"], self.company.ids))
        self.assertEqual([sheet.cells.get((row, 1)) for row in (1, 2, 3)], self.contacts.mapped("name"))
        self.assertEqual(sheet.images(1, 2), [content(self.contacts[0].image_512)])
        self.assertEqual(sheet.images(2, 2), [content(self.contacts[1].image_512)])
        self.assertEqual(sheet.images(3, 2), [])

    def test_picture_already_on_the_row_is_not_repeated(self):
        self.contacts[0].image_1920 = self.red
        sheet = Sheet(self.export(["name", "image_1920", "child_ids/image_1920"], self.company.ids))
        self.assertEqual(sheet.images(1, 1), [content(self.company.image_512)])
        self.assertEqual(sheet.images(1, 2), [content(self.contacts[1].image_512)],
                         "the contact with the image of the company is not repeated (eCommerce keeps the "
                         "main image of a product as its first media)")

    def test_original_size_and_records_without_picture(self):
        self.env["ir.config_parameter"].sudo().set_int("cux_export_images.picture_size", 0)
        records = self.company | self.contacts[2]
        sheet = Sheet(self.export(["name", "image_1920"], records.ids))
        rows = {sheet.cells[row, 0]: row for row in (1, 2)}
        self.assertEqual(sheet.images(rows[self.company.name], 1), [content(self.company.image_1920)])
        self.assertEqual(sheet.images(rows[self.contacts[2].name], 1), [])

    def test_grouped_export(self):
        sheet = Sheet(self.export(["name", "image_1920", "child_ids/image_1920"], self.company.ids, ["type"]))
        rows = [row for (row, col), text in sheet.cells.items() if col == 0 and text == self.company.name]
        self.assertEqual(len(rows), 1)
        self.assertEqual(sheet.images(rows[0], 1), [content(self.company.image_512)])
        self.assertEqual(len(sheet.images(rows[0], 2)), 2)

    def test_limit_of_pictures(self):
        self.env["ir.config_parameter"].sudo().set_int("cux_export_images.max_pictures", 2)
        sheet = Sheet(self.export(["name", "image_1920", "child_ids/image_1920"], self.company.ids))
        self.assertEqual(len(sheet.images(1, 1)) + len(sheet.images(1, 2)), 2)
        self.assertTrue(sheet.cells.get((1, 2)), "a note says the file holds the first pictures only")

    def test_csv_export_is_unchanged(self):
        data = self.export(["name", "image_1920"], self.company.ids, url="/web/export/csv").decode()
        self.assertIn("CUX Export Company", data)
        self.assertGreater(len(data), 1000, "the image in base64, as before")
