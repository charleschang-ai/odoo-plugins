{
    "name": "Sticky List Header | Freeze Header & Remember Column Widths",
    "version": "20.0.1.0.0",
    "category": "Web",
    "summary": "Freeze the header of embedded line lists and keep manually "
               "resized column widths across page reloads.",
    "description": """
List UX: Sticky Line Headers and Persistent Column Widths
=========================================================

Sticky line headers
-------------------
* The line lists embedded in form views (sales order lines, purchase order
  lines, and every other one2many/many2many list) keep their column headers
  visible while scrolling through the lines.
* When a list grows beyond the available height, it scrolls inside the form
  and the header row stays frozen at the top.

Persistent column widths
------------------------
* When a column of a list is resized by dragging its border, the widths of
  the list are remembered and restored the next time the list is displayed,
  including after a page reload.
* Widths are stored per list view (and per embedded list field) in the
  browser, the same way Odoo remembers the optional columns of a list.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["web"],
    "assets": {
        "web.assets_backend": [
            "cux_web_list_ux/static/src/scss/list_sticky_header.scss",
            "cux_web_list_ux/static/src/js/list_column_width_persist.js",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 9,
    "currency": "USD",
}
