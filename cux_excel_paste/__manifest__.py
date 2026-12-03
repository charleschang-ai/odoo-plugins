{
    "name": "Paste from Excel | Copy & Paste Excel Rows into Order Lines and Lists",
    "version": "20.0.1.2.0",
    "category": "Productivity",
    "summary": "Copy cells in Excel and paste them into the lines of any document, "
               "or into list views to create records, with automatic column matching.",
    "description": """
Paste from Excel
================

Copy a block of cells in Excel (or WPS, Google Sheets, LibreOffice) and paste
it into Odoo: no file to save, no import template to prepare.

Where
-----
* Into the lines of any document being edited (sales order, request for
  quotation, invoice, bill, picking, ...): every one2many list of a form gets a
  "Paste from Excel" button next to "Add a line", and Ctrl+V with several
  cells on the list opens the paste dialog. The pasted rows become new lines
  of the unsaved document: nothing is written until the document is saved, and
  discarding the changes removes them.
* Into list views of the models allowed in the settings (products and contacts
  by default): "Paste from Excel" in the cog menu, or Ctrl+V on the list. The
  records are created right away, with an "Undo" button on the confirmation.

Columns
-------
* The header row is optional: it is detected, and its titles are matched with
  the column labels of the list and common synonyms (Chinese and English:
  品名, 数量, 单价, Qty, Unit Price, ...).
* Without header, the columns are recognized from their content: a column whose
  values are found as products is the product, a column equal to the product of
  two others is a line total (ignored), integers are quantities, decimals are
  prices, percentages are discounts, dates are dates, long texts describe the line.
* The column order of the list does not matter: every pasted column has a
  searchable drop-down, with the suggested fields first, then the columns of
  the list, its hidden columns and every other writable field of the model,
  custom fields included. A column pasted into a field the list does not show
  is saved all the same.
* Headers are matched with the field labels in every installed language and
  in 18 more languages read from the translations shipped with the modules
  (Traditional Chinese, Japanese, Korean, Vietnamese, Thai, German, French,
  Spanish, ...), the technical names and a vocabulary of usual titles in
  these languages; brackets ("单价(元)") and near spellings ("物料编号") are
  understood, and a header must fit the content of its column (a date never
  goes into a number).
* Traditional Chinese and Japanese kanji are compared as Simplified Chinese,
  accents and full-width characters are ignored: "數量", "単価", "Quantité" and
  "ＱＴＹ" are recognized, and a product pasted as "辦公桌" finds "办公桌".
* A corrected layout is remembered, per customer or vendor and per list, so the
  next paste with the same columns is mapped right away.
* The title of a column whose field was changed by hand is learned on its own:
  it is understood the same way in any later spreadsheet, whatever the other
  columns.

Values
------
* Numbers with thousands separators, currency symbols, units ("10 pcs", "10个"),
  percentages, full-width digits; dates in the usual formats (2026/11/27,
  27.11.2026, 2026年11月27日, Excel serial numbers); yes/no; selection labels.
* Records (products, units, taxes, accounts, ...) are found by internal
  reference, barcode or name, then by a partial name. A cell that matches no
  record or several records is shown in red with the candidates: the record
  picked by hand is remembered for this customer or vendor.
* Total rows ("合计", "Total") are skipped.

Problems are never dropped silently
-----------------------------------
* A cell whose content cannot be read (a number, a date, a record that is not
  found) makes its row an error: the row is not added with a value missing.
* The rows with a problem are counted, can be shown alone ("Problems"), fixed
  in place, or left out with "Skip these rows". Adding while problems remain
  asks for a confirmation first.
* The values of a column that cannot be used are handled together with
  "Handle them all": for each distinct value, create the record from its name,
  create it from its form, pick an existing record, leave the cells empty
  (the rows are added without this value) or skip the rows; "Apply to all"
  gives one choice to every value. Records that need more than a name
  (accounts, taxes, units, ...) are only created from their form.
* A row that fails when it is added (refused by the server, a record deleted
  in the meantime) does not stop the others: they are added, while the failed
  rows stay in the dialog with the reason, to be fixed and added again, or
  skipped.

Accounting
----------
* Journal items: 科目 / 摘要 / 借方 / 贷方 / 往来单位 are recognized; accounts are
  found by code ("1001"), by name, or by "code name"; a line of an invoice or
  of an entry may have no product.
* Taxes are found by their rate ("13%") among the sales taxes on a sales
  document and the purchase taxes on a purchase document.
* Products are also found by the code or name their vendor uses (vendor
  pricelists) on the documents of that vendor.
* A total row at the bottom of the grid adds up the quantities and amounts of
  the rows that will be added and compares them with the total row of the
  pasted table; with debits and credits, it tells whether they balance.

Same result as typing
---------------------
* The lines are computed server side through the standard onchanges, one field
  at a time in the order a user would fill them (product, unit, quantity,
  then price and description): prices from the pricelist, taxes, units and
  descriptions are exactly those of a manual entry, while the pasted prices and
  descriptions are kept.

Memory
------
* Settings > Technical > Paste from Excel lists the remembered column layouts,
  the learned column titles and the learned names, which can be corrected or
  deleted.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["base_setup", "web"],
    "data": [
        "security/ir.access.csv",
        "views/paste_memory_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "cux_excel_paste/static/src/scss/paste_dialog.scss",
            "cux_excel_paste/static/src/js/clipboard.js",
            "cux_excel_paste/static/src/js/paste_batch_dialog.js",
            "cux_excel_paste/static/src/js/paste_batch_dialog.xml",
            "cux_excel_paste/static/src/js/paste_dialog.js",
            "cux_excel_paste/static/src/js/paste_dialog.xml",
            "cux_excel_paste/static/src/js/paste_targets.js",
            "cux_excel_paste/static/src/js/list_renderer_patch.js",
            "cux_excel_paste/static/src/js/cog_menu_item.js",
            "cux_excel_paste/static/src/js/cog_menu_item.xml",
        ],
        "web.assets_unit_tests": [
            "cux_excel_paste/static/tests/**/*.test.js",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
