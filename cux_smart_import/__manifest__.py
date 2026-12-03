{
    "name": "Smart Import | Import Excel, Word & PDF with Pictures",
    "version": "20.0.1.0.0",
    "category": "Hidden",
    "summary": "Import the Excel, CSV, Word and PDF files of customers and vendors as they "
               "are, with the pictures of their cells; plugins add what can be imported.",
    "description": """
Smart Import
============

Import a customer's or vendor's file as it is: no import template to
prepare, no column to rename.

* "Smart Import" in the gear menu of the list views of the models a plugin
  supports: products (``cux_smart_import_product``), sales orders
  (``cux_smart_import_sale``), purchase orders (``cux_smart_import_purchase``).
* Excel (.xlsx, .xls), CSV, Word (.docx) and PDF files printed from a
  program. Title rows above the table are skipped: the header row is
  detected, and can be changed. Every sheet can be chosen.
* The columns are matched with the fields by the engine of "Paste from Excel"
  (``cux_excel_paste``), completed with the usual column titles of each kind
  of document. A confirmed layout is remembered for the next file with the
  same columns, and the records picked by hand are remembered too.
* Pictures of the cells are imported with their row: floating pictures, WPS
  pictures embedded in cells (``DISPIMG``), Excel 365 pictures placed in
  cells and pictures in the tables of Word documents.
* Orders: the customer or vendor, the references, dates and notes written
  around the table are read; one draft order is created with its lines, the
  total of the file is checked, the file is kept in the chatter.
* Nothing is written before the preview is confirmed. Every import is kept as
  an import job, with its file, its errors and an "Undo" button.

The design of the module, the sample files of its tests and the next steps
(AI assistance) are described in ``doc/design.md``.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["cux_excel_paste"],
    "external_dependencies": {"python": ["openpyxl", "xlrd"]},
    "data": [
        "security/ir.access.csv",
        "views/smart_import_job_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "cux_smart_import/static/src/**/*",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
