{
    "name": "Online Spreadsheet | Edit Excel Attachments Online, Collaborative",
    "version": "20.0.1.2.0",
    "category": "Productivity",
    "summary": "Open the Excel attachments of any document online: edit them in a spreadsheet, "
               "save them back as a new file, the original file is kept.",
    "description": """
Online Spreadsheet
==================

Edit the Excel (.xlsx) attachments of any document in the browser, with the
spreadsheet engine of Odoo Community (o-spreadsheet).

* An .xlsx attachment in the chatter opens online: click its card or the
  "Edit online" button. The first opening makes an online spreadsheet from the
  file, the next ones open the same spreadsheet. The attachment itself is never
  changed by the editing.
* The spreadsheet belongs to the document of the attachment: whoever may read
  the document may open it, whoever may modify the document may edit it. A
  user who may only read the document gets a read-only preview of the file.
* Several users edit the same spreadsheet at the same time: every change is
  saved at once and shown to the others live (through the bus), with their
  selections; the number of other editors shows next to the save status. A
  user who may only read the document follows the changes without editing.
  Changes made on the same cells at the same time are merged as in
  o-spreadsheet (the second one is rebased on the first).
* "Insert in an Online Spreadsheet" in the gear menu of the list and pivot
  views adds the records (list) or the pivot table shown to a new sheet of a
  spreadsheet, new or existing. The cells are ODOO.LIST / PIVOT formulas: the
  values follow the records.
* The "Online Spreadsheets" menu shows the spreadsheets as cards with a
  picture of their content.
* "Download" gives the spreadsheet as an .xlsx file. "Save as New File" adds
  it to the document as a new attachment (name_v2.xlsx, name_v3.xlsx, ...),
  with a message in the chatter. "Replace Original File" writes it in the
  source attachment, after keeping a copy of the previous content on the
  spreadsheet.
* Opening a file lists what the online spreadsheet does not keep from it
  (fonts, some alignments, borders and number formats, comments, print
  settings, WPS cell pictures, ...), so nobody overwrites a carefully laid out
  template without knowing.
* The xlsx files are corrected before the conversion, where o-spreadsheet
  would change the data: text that looks like a number ("0012", ID numbers,
  "5%") stays text, formulas filled down keep their string literals, inline
  strings and files written by other programs (absolute paths, drawings
  without prefix) open with their text and pictures, the default style of WPS
  files (font size, vertical centering) is kept. On export, the invalid empty
  error style of data validations is removed.
* Pictures embedded in cells by WPS (=DISPIMG) are shown as pictures placed
  on their cells, fitted to them, and kept in the exported files. Chinese text
  in number formats and in the formats of TEXT() ("yyyy年m月d日", "¥#,##0.00")
  is understood.
* Versions: one is kept when somebody starts editing, every half hour of
  editing and before a restore. "Versions" in the editor saves a named
  version, shows an older one read-only and puts it back (the current
  content is kept as a version first).
* "New online spreadsheet" in the chatter top bar creates a blank spreadsheet
  on the document, announced by a message with a link to it. The name of a
  spreadsheet is edited in the editor.
* "Online Spreadsheets" lists the spreadsheets one may open. New blank
  spreadsheets are created there, and "Import Excel" makes a spreadsheet of an
  .xlsx file of the computer (the file is kept as its source file).
* "Back", at the left of the editor's top bar, returns to the page the
  spreadsheet was opened from.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["bus", "mail", "spreadsheet"],
    "data": [
        "security/ir.access.csv",
        "views/cux_spreadsheet_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "cux_spreadsheet/static/src/assets/**/*",
            "cux_spreadsheet/static/src/bundle/**/*.scss",
        ],
        "web.assets_backend_lazy": [
            "cux_spreadsheet/static/src/lazy/**/*",
        ],
        "spreadsheet.o_spreadsheet": [
            "cux_spreadsheet/static/src/bundle/**/*.js",
            "cux_spreadsheet/static/src/bundle/**/*.xml",
        ],
    },
    "installable": True,
    "application": True,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
