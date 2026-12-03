{
    "name": "Word Preview | Preview DOC/DOCX Attachments in Chatter",
    "version": "20.0.1.0.0",
    "category": "Productivity",
    "summary": "Preview the Word attachments (.doc, .docx) of any document in the browser.",
    "description": """
Word Preview
============

Open the Word attachments of the chatter in a read-only preview: click their
card or the "Preview" button. Nothing changes in the file.

* .docx files are drawn in the browser (docx-preview, Apache-2.0, with JSZip,
  MIT, shipped in static/vendor): nothing to install on the server.
* Old .doc files (Word 97-2003, also .wps files of WPS) are converted to PDF
  by LibreOffice when it is installed on the server, and shown in the PDF
  viewer as laid out in Word. The PDF is made once per file content and kept
  30 days in the data directory. With LibreOffice, "Page view" shows a .docx
  file the same way.
* Without LibreOffice, a .doc file shows its text: paragraphs, tables, page
  breaks and headings, without pictures, formatting, headers or footers.
* Files named .doc that are really RTF files or web pages (saved by Word, WPS
  or other software) are recognised by their content: web pages are shown
  without their scripts, RTF files need LibreOffice.
* The preview is isolated from the page: a sandboxed frame without scripts,
  which loads nothing from outside (pictures are embedded).

LibreOffice
-----------
Install LibreOffice and Chinese fonts on the Odoo server, for instance on
Debian/Ubuntu: ``apt install libreoffice-writer fonts-noto-cjk``. The program
is found on the PATH (soffice) or in the usual folders; another path is set in
the system parameter ``cux_doc_preview.soffice_path``. Other parameters:
``cux_doc_preview.timeout`` (seconds, default 60) and
``cux_doc_preview.max_size_mb`` (default 50).
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["mail"],
    "assets": {
        "web.assets_backend": [
            "cux_doc_preview/static/src/**/*",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 9,
    "currency": "USD",
}
