"""Text of the Apps Store pages (English only, as the store requires).

HTML entities and <b> are allowed in the texts. Pictures are named after the
files written by the screenshot scenarios in shots/.
"""

SUPPORT = "18438630181@163.com"

EVERYWHERE = "Community and Enterprise, on-premise and Odoo.sh"
NO_ONLINE = (
    "Does it work on Odoo Online?",
    "No: Odoo Online does not accept third-party modules. It works on Odoo.sh and on-premise, "
    "Community and Enterprise.",
)

SMART_IMPORT_FAQ = [
    ("Which files can be imported?",
     "Excel (.xlsx, .xls), CSV, Word (.docx) and PDF files printed from a program. A scanned PDF "
     "(pictures of pages) contains no text: it is reported as unreadable instead of importing nothing."),
    ("Why are Paste from Excel and Smart Import added with it?",
     "Smart Import reads the file and Paste from Excel matches its columns with the fields: both are "
     "installed with this module. You also get Paste from Excel to paste cells into any document."),
    ("Can I undo an import?",
     "Yes. Every import is kept as an import job, with its file and its errors; Undo removes what it created."),
]

PAGES = {
    # ------------------------------------------------------------------ paste
    "cux_excel_paste": {
        "title": "Paste from Excel",
        "kicker": "COPY IN EXCEL &middot; PASTE IN ODOO",
        "subtitle": "Copy a block of cells in Excel, WPS, Google Sheets or LibreOffice and paste it into "
                    "the lines of any document &mdash; the columns are matched for you.",
        "intro": "No file to save, no import template to prepare. Order lines, bill lines, journal items, "
                 "pickings: every line list gets a <b>Paste from Excel</b> button and accepts <b>Ctrl+V</b>. "
                 "The lines go through the standard onchanges, so prices, taxes and descriptions are exactly "
                 "those of a manual entry.",
        "stats": [("Ctrl+V", "on any line list"), ("18+", "extra languages for headers"),
                  ("0", "rows dropped silently")],
        "pain_title": "Typing lines from a spreadsheet is slow and error-prone",
        "pain_intro": "Customers and vendors send their lists in Excel. The standard import needs a saved file, "
                      "a template and the exact column names &mdash; and it cannot fill the lines of the order "
                      "you are editing.",
        "without": [
            "Retyping 50 order lines one by one",
            "Saving a file and renaming columns to fit the import template",
            "Products not found because the customer uses their own names",
            "A wrong cell silently dropped, found out at invoicing",
            "No way to add lines to a document that is not saved yet",
        ],
        "with": [
            "Select the cells, Ctrl+V on the lines: done",
            "Header optional: columns recognized from their titles or content",
            "&ldquo;数量&rdquo;, &ldquo;Qty&rdquo;, &ldquo;Quantit&eacute;&rdquo;, &ldquo;單價&rdquo; all understood",
            "Unknown values shown in red, picked once, remembered per partner",
            "Nothing written until you save the document",
        ],
        "features_title": "Everything the paste understands",
        "features": [
            ("&#128203;", "Any line list", "Sales and purchase order lines, invoice and bill lines, journal "
             "items, pickings: every one2many list of a form being edited."),
            ("&#128209;", "List views too", "Paste into the products or contacts list (models chosen in "
             "Settings) to create the records at once, with an Undo button."),
            ("&#129504;", "Automatic column matching", "Headers matched with the field labels in every installed "
             "language and 18 more, synonyms and near spellings; without header, columns are recognized "
             "from their content."),
            ("&#128269;", "Records found for you", "Products, units, taxes and accounts found by internal "
             "reference, barcode or name, and by the vendor's own product code on purchases."),
            ("&#128290;", "Values cleaned", "Thousands separators, currency symbols, units (10 pcs, 10个), "
             "full-width digits, dates in every usual format, Excel serial dates."),
            ("&#9888;&#65039;", "Problems never dropped", "A cell that cannot be read makes its row an error: fix "
             "it in place, handle all the values of a column at once, or skip the rows."),
            ("&#128190;", "Layouts remembered", "A corrected layout is remembered per customer or vendor and per "
             "list; the learned titles and names can be reviewed in Settings."),
            ("&#9878;&#65039;", "Same result as typing", "Lines are filled through the standard onchanges in the "
             "order a user types them: pricelist prices, taxes and descriptions as for a manual entry."),
            ("&#128202;", "Totals checked", "A total row adds up quantities and amounts and compares them with "
             "the total row of the pasted table; debits and credits must balance."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo data.",
        "screens": [
            {"kicker": "ORDER LINES", "title": "Paste a customer's table straight into a quotation",
             "text": "Ctrl+V on the order lines opens the paste dialog: every column gets its field, every cell "
                     "shows what it becomes. The header row is optional and its titles may be in any language.",
             "images": ["paste_01_dialog.png"]},
            {"kicker": "PROBLEMS", "title": "Nothing is lost on the way",
             "text": "A cell that matches no record, or several, is shown in red with the candidates. Pick one, "
                     "create the record, leave the cell empty or skip the row &ndash; for one value or for all "
                     "of them. The choice is remembered for this partner.",
             "images": ["paste_02_problems.png"]},
            {"kicker": "RESULT", "title": "Lines priced as if typed by hand",
             "text": "The lines are added to the unsaved order with the prices, taxes and descriptions Odoo "
                     "computes; the pasted prices and descriptions are kept. Discard the changes and they are gone.",
             "images": ["paste_03_lines.png"]},
            {"kicker": "LIST VIEWS", "title": "Create products or contacts from a paste",
             "text": "In the products list, Ctrl+V (or <b>Paste from Excel</b> in the gear menu) creates the "
                     "records at once, with an Undo button on the confirmation.",
             "images": ["paste_04_records.png"]},
        ],
        "steps_title": "Three steps, no template",
        "steps": [
            ("Copy", "Select the cells in Excel, WPS, Google Sheets or LibreOffice, with or without the header."),
            ("Paste", "Click the lines of the document (or a list) and press Ctrl+V, or use the "
                      "<b>Paste from Excel</b> button."),
            ("Check &amp; add", "Review the columns and the rows with a problem, add the lines, save the "
                                "document as usual."),
        ],
        "tech": [
            "Odoo 20 module, no external service: no data leaves your server",
            "Lines computed server side through the standard onchanges",
            "Every model, custom fields and custom models included",
            "A column may go into a field the list does not show",
            "Learned layouts, titles and names under Settings &rsaquo; Technical",
            "List models allowed in Settings (products and contacts by default)",
            "Simplified &amp; Traditional Chinese, Japanese and 18 more header languages",
            EVERYWHERE,
        ],
        "related": [
            ("Smart Import: Sales Orders / Purchase Orders / Products",
             "Import a whole file &ndash; Excel, Word or PDF &ndash; with the same matching engine."),
            ("Export with Pictures", "Export records to Excel with their images, change them, import them back."),
        ],
        "faq": [
            ("Does it work with Google Sheets, WPS or LibreOffice?",
             "Yes. Every program that copies cells as text works: Excel, WPS, Google Sheets, LibreOffice."),
            ("Is anything saved before I click Save?",
             "No. On a document the pasted rows become new unsaved lines; discarding the changes removes them. "
             "In a list view the records are created right away, with an Undo button."),
            ("My customer uses their own product names. Will it find my products?",
             "Products are found by internal reference, barcode, name and partial name. A product picked by hand "
             "for a name is remembered for this customer; vendor product codes are used on purchases."),
            ("Which lists can I paste into?",
             "Every line list of a form being edited. For list views, the models are chosen in Settings "
             "(products and contacts by default)."),
            NO_ONLINE,
        ],
        "banner_tagline": "Copy cells in Excel, press Ctrl+V on any order lines.",
        "banner_points": ["Columns matched automatically", "Prices & taxes as if typed", "Nothing dropped silently"],
        "banner_shot": "paste_01_dialog.png",
    },

    # ------------------------------------------------------------ smart sale
    "cux_smart_import_sale": {
        "title": "Smart Import: Sales Orders",
        "kicker": "CUSTOMER PO &rarr; DRAFT QUOTATION",
        "subtitle": "Turn the purchase order a customer sent you &mdash; Excel, Word or PDF, in their own "
                    "layout &mdash; into a draft quotation.",
        "intro": "Choose the file from the gear menu of the quotations. The customer, their order number and the "
                 "delivery date are read above the table, the lines are matched, prices and taxes are computed "
                 "as if typed. Nothing is written before you confirm the preview.",
        "stats": [("4 formats", "Excel, CSV, Word, PDF"), ("0 template", "the customer's layout as it is"),
                  ("1 click", "Undo of a whole import")],
        "pain_title": "Customer orders arrive in every layout",
        "pain_intro": "Each customer has their own purchase order form. Retyping them is slow, and the standard "
                      "import cannot read a PDF or a Word file.",
        "without": [
            "Retyping each customer PO line by line",
            "Copying the PO number and delivery date by hand",
            "PDF and Word orders that cannot be imported at all",
            "Customer product names that match nothing in Odoo",
            "No trace of the file an order came from",
        ],
        "with": [
            "Choose the file: customer, PO number, dates and lines are read",
            "Excel, CSV, Word and PDF printed from a program",
            "Customer product names learned per customer",
            "Prices &amp; taxes computed as typed, the prices of the file kept",
            "File kept in the chatter, every import kept with Undo",
        ],
        "features_title": "From the customer's file to your quotation",
        "features": [
            ("&#128196;", "Any customer layout", "Title rows above the table are skipped, the header row is "
             "detected (and can be changed), every sheet can be chosen."),
            ("&#127970;", "Header fields read", "Customer, customer reference, order and delivery dates, notes: "
             "read in the text around the table, in Chinese or English."),
            ("&#129513;", "Lines matched", "Products by code, barcode or name (names learned per customer), "
             "quantities, units (pcs, 个, 米), prices and discounts."),
            ("&#9878;&#65039;", "Same as typing", "Prices, taxes and descriptions computed through the standard "
             "onchanges; the prices of the file are kept."),
            ("&#128202;", "Total checked", "The total of the file is compared with the total of the new quotation."),
            ("&#8617;&#65039;", "Import jobs with Undo", "Every import is kept with its file and its errors; Undo "
             "removes what it created."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo data and a sample customer PO.",
        "screens": [
            {"kicker": "PREVIEW", "title": "Customer, PO number and lines &mdash; before anything is created",
             "text": "The fields written above the table are read, the lines are matched and checked. "
                     "The original file can be shown next to the preview.",
             "images": ["si_sale_01_preview.png"]},
            {"kicker": "RESULT", "title": "A draft quotation, with the file in the chatter",
             "text": "One draft quotation per file: nothing is confirmed or sent. The purchase order file and "
                     "its notes are kept in the chatter.",
             "images": ["si_sale_02_order.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Open Smart Import", "Sales &rsaquo; Quotations &rsaquo; gear menu &rsaquo; <b>Smart Import</b>."),
            ("Choose the file", "Drop the customer's Excel, Word or PDF purchase order."),
            ("Check &amp; create", "Review the customer, the fields and the lines, create the draft quotation."),
        ],
        "tech": [
            "Installs Paste from Excel and the Smart Import engine with it",
            "PDF files printed from a program (scans are reported as unreadable)",
            "Customer picked by hand remembered for the next file",
            "Simplified &amp; Traditional Chinese and English documents",
            "Every import kept as a job, with its file and its errors",
            EVERYWHERE,
        ],
        "related": [
            ("Smart Import: Purchase Orders", "Vendor quotations become requests for quotation."),
            ("Smart Import: Products", "Product lists and catalogs, with their pictures."),
        ],
        "faq": SMART_IMPORT_FAQ + [
            ("Is the order confirmed?", "No. A draft quotation is created; you confirm and send it as usual."),
            ("What if the customer is not found?",
             "Pick the customer in the preview, or create it there; the choice is remembered for the next file."),
            NO_ONLINE,
        ],
        "banner_tagline": "Customer purchase orders in Excel, Word or PDF become draft quotations.",
        "banner_points": ["Customer, PO number & dates read", "Lines matched, prices as typed",
                          "File kept in the chatter"],
        "banner_shot": "si_sale_01_preview.png",
    },

    # -------------------------------------------------------- smart purchase
    "cux_smart_import_purchase": {
        "title": "Smart Import: Purchase Orders",
        "kicker": "VENDOR QUOTATION &rarr; RFQ",
        "subtitle": "Turn the quotation a vendor sent you &mdash; Excel, Word or PDF, in their own layout "
                    "&mdash; into a draft request for quotation.",
        "intro": "Choose the file from the gear menu of the requests for quotation. The vendor, their quotation "
                 "number and the delivery date are read above the table, the lines are matched with your "
                 "products, also through the vendor's own product codes. Nothing is written before you confirm.",
        "stats": [("4 formats", "Excel, CSV, Word, PDF"), ("0 template", "the vendor's layout as it is"),
                  ("1 click", "Undo of a whole import")],
        "pain_title": "Every vendor quotes in their own format",
        "pain_intro": "Vendor quotations come as PDF, Word or Excel files with the vendor's codes and names. "
                      "Typing them into an RFQ takes time and invites mistakes.",
        "without": [
            "Retyping vendor quotations line by line",
            "Vendor codes that match none of your products",
            "Quotation numbers and dates copied by hand",
            "PDF quotations that cannot be imported",
        ],
        "with": [
            "Vendor found by name, also in the letterhead",
            "Vendor product codes and names matched (vendor pricelists)",
            "Quotation number and delivery date read above the table",
            "Excel, CSV, Word and PDF printed from a program",
        ],
        "features_title": "From the vendor's file to your RFQ",
        "features": [
            ("&#127981;", "Vendor recognized", "Found by name in the fields above the table or in the letterhead; "
             "a vendor picked by hand is remembered."),
            ("&#129513;", "Lines matched", "Products by code, barcode or name, names learned per vendor, vendor "
             "product codes, quantities, units, prices and discounts."),
            ("&#128202;", "Total checked", "The total of the file is compared with the total of the new order."),
            ("&#128206;", "File kept", "The quotation file and its notes are kept in the chatter of the order."),
            ("&#128221;", "Draft only", "The order is a draft request for quotation: nothing is confirmed or sent."),
            ("&#8617;&#65039;", "Import jobs with Undo", "Every import is kept with its file and its errors."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo data and a sample vendor quotation.",
        "screens": [
            {"kicker": "PREVIEW", "title": "Vendor, quotation number and lines, checked before creating",
             "text": "The vendor and the references are read above the table, the lines are matched with your "
                     "products. Cells that need a decision are shown in red.",
             "images": ["si_purchase_01_preview.png"]},
            {"kicker": "RESULT", "title": "A draft RFQ with the vendor's file",
             "text": "The request for quotation is created with its lines and the file in the chatter.",
             "images": ["si_purchase_02_order.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Open Smart Import", "Purchase &rsaquo; Requests for Quotation &rsaquo; gear menu &rsaquo; "
                                  "<b>Smart Import</b>."),
            ("Choose the file", "Drop the vendor's Excel, Word or PDF quotation."),
            ("Check &amp; create", "Review the vendor, the fields and the lines, create the draft RFQ."),
        ],
        "tech": [
            "Installs Paste from Excel and the Smart Import engine with it",
            "PDF files printed from a program (scans are reported as unreadable)",
            "Vendor product codes taken from the vendor pricelists",
            "Simplified &amp; Traditional Chinese and English documents",
            "Every import kept as a job, with its file and its errors",
            EVERYWHERE,
        ],
        "related": [
            ("Smart Import: Sales Orders", "Customer purchase orders become draft quotations."),
            ("Smart Import: Products", "Product lists and catalogs, with their pictures."),
        ],
        "faq": SMART_IMPORT_FAQ + [
            ("Is the purchase order confirmed or sent?", "No. A draft request for quotation is created."),
            NO_ONLINE,
        ],
        "banner_tagline": "Vendor quotations in Excel, Word or PDF become draft RFQs.",
        "banner_points": ["Vendor & quotation number read", "Vendor product codes matched",
                          "File kept in the chatter"],
        "banner_shot": "si_purchase_01_preview.png",
    },

    # --------------------------------------------------------- smart product
    "cux_smart_import_product": {
        "title": "Smart Import: Products",
        "kicker": "PRODUCT LISTS &amp; CATALOGS, WITH PICTURES",
        "subtitle": "Import products from any Excel or CSV file &mdash; and the pictures in its cells become "
                    "the product images.",
        "intro": "A vendor's catalog, a price list, a sheet made in WPS: choose it in the gear menu of the "
                 "products, whatever its columns. Existing products are found by internal reference, barcode or "
                 "name and updated; the others are created.",
        "stats": [("3 kinds", "of cell pictures read"), ("0 template", "any column layout"),
                  ("1 click", "Undo of a whole import")],
        "pain_title": "Product catalogs come with pictures &mdash; the standard import ignores them",
        "pain_intro": "Vendors send catalogs with a picture on each row. The standard import reads text only, "
                      "and needs the columns renamed first.",
        "without": [
            "Uploading product images one by one",
            "Renaming columns to fit the import template",
            "Duplicates when a price list updates existing products",
            "WPS &ldquo;embedded in cell&rdquo; pictures lost",
        ],
        "with": [
            "Pictures of the rows become the product images",
            "Floating, WPS and Excel 365 in-cell pictures read",
            "Update existing products, create the others",
            "Columns matched automatically, in Chinese or English",
        ],
        "features_title": "What is imported",
        "features": [
            ("&#128444;&#65039;", "Pictures", "Floating pictures, WPS pictures embedded in cells (DISPIMG) and "
             "Excel 365 pictures placed in cells become the product images."),
            ("&#127991;&#65039;", "Every usual column", "Names, internal references, barcodes, prices, costs, "
             "categories, units, taxes, product types, descriptions, weights, tags."),
            ("&#128260;", "Update or create", "Products matched on internal reference, barcode or name: a price "
             "list or a picture catalog updates the existing products."),
            ("&#128209;", "Templates and variants", "Smart Import in the gear menu of both product lists."),
            ("&#128064;", "Preview first", "Every row and picture is shown before anything is written."),
            ("&#8617;&#65039;", "Import jobs with Undo", "Every import is kept with its file and its errors."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with a sample catalog made in WPS.",
        "screens": [
            {"kicker": "PREVIEW", "title": "Rows, columns and pictures before importing",
             "text": "The columns are matched with the product fields, the picture of each row is shown in "
                     "its line.",
             "images": ["si_product_01_preview.png"]},
            {"kicker": "RESULT", "title": "Products created with their images",
             "text": "The new products have their image; the existing ones are updated.",
             "images": ["si_product_02_products.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Open Smart Import", "Inventory or Sales &rsaquo; Products &rsaquo; gear menu &rsaquo; "
                                  "<b>Smart Import</b>."),
            ("Choose the file", "Drop the Excel or CSV catalog, with its pictures."),
            ("Check &amp; import", "Review the columns and the rows, import."),
        ],
        "tech": [
            "Installs Paste from Excel and the Smart Import engine with it",
            "Pictures of .xlsx files: floating, WPS DISPIMG, Excel 365 in-cell",
            "Matching on internal reference, barcode or name",
            "Every import kept as a job, with its file and its errors",
            EVERYWHERE,
        ],
        "related": [
            ("Smart Import: Product Updates", "Update products found by internal reference and name together, "
             "with conflicts listed."),
            ("Export with Pictures", "Export products with their images to Excel, change them, import them back."),
        ],
        "faq": SMART_IMPORT_FAQ + [
            ("Will a price list create duplicates?",
             "No. Rows are matched with the existing products on internal reference, barcode or name and "
             "update them; only the others are created."),
            NO_ONLINE,
        ],
        "banner_tagline": "Import products from any Excel file, with the pictures of its cells.",
        "banner_points": ["Row pictures become product images", "WPS & Excel 365 in-cell pictures",
                          "Update existing, create others"],
        "banner_shot": "si_product_01_preview.png",
    },

    # -------------------------------------------------- smart product update
    "cux_smart_import_product_update": {
        "title": "Smart Import: Product Updates",
        "kicker": "SAFE BULK UPDATES OF PRODUCTS",
        "subtitle": "Update your products from any Excel file, finding each one by its internal reference "
                    "<u>and</u> its name &mdash; and never create a product twice.",
        "intro": "A key of two columns is safer than one: a row updates the product that has both its internal "
                 "reference and its name. Rows that conflict with another product are listed instead of being "
                 "imported, and the internal reference and name of the products are kept as they are.",
        "stats": [("2 columns", "as the matching key"), ("0", "duplicate products"),
                  ("100%", "conflicts listed")],
        "pain_title": "One wrong match overwrites the wrong product",
        "pain_intro": "Matching on a reference alone breaks when references are reused; matching on a name alone "
                      "breaks on spaces and full-width brackets.",
        "without": [
            "A reused internal reference updates the wrong product",
            "&ldquo;（计价单位：台）&rdquo; does not match &ldquo;(计价单位: 台)&rdquo;",
            "Unknown rows silently create new products",
        ],
        "with": [
            "Reference + name must both match",
            "Names compared without spaces, case and full-width differences",
            "&ldquo;Update existing records only&rdquo;: unknown rows listed, nothing created",
        ],
        "features_title": "Built for safe updates",
        "features": [
            ("&#128273;", "Two-column key", "&ldquo;Internal Reference + Name&rdquo;: a row updates the product "
             "that has both."),
            ("&#128269;", "Tolerant names", "Spaces, case and full-width / half-width differences are ignored."),
            ("&#9888;&#65039;", "Conflicts listed", "A row whose reference belongs to a product with another name "
             "(or the reverse) is listed with that product, not imported."),
            ("&#128683;", "Update only", "With &ldquo;Update the existing records only&rdquo;, unmatched rows are "
             "listed and nothing is created."),
            ("&#128274;", "Key kept", "The internal reference and the name of the products are not changed."),
            ("&#8617;&#65039;", "Undo", "Every import is kept as a job with Undo."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo products.",
        "screens": [
            {"kicker": "PREVIEW", "title": "Any price list, columns matched",
             "text": "Choose &ldquo;Update the existing records only&rdquo; and the key &ldquo;Internal Reference + "
                     "Name&rdquo;, then the file: its columns are matched with the product fields. Names written "
                     "with a space or full-width brackets still match.",
             "images": ["si_update_01_preview.png"]},
            {"kicker": "CONFLICTS", "title": "Doubtful rows are listed, not imported",
             "text": "A reference that belongs to a product with another name, a name that belongs to another "
                     "reference, a row that matches no product: each is listed with the reason, and nothing is "
                     "created.",
             "images": ["si_update_02_result.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Open Smart Import", "Products &rsaquo; gear menu &rsaquo; <b>Smart Import</b>."),
            ("Choose the file and the key", "Pick &ldquo;Internal Reference + Name&rdquo; and the columns."),
            ("Check &amp; update", "Review conflicts and unmatched rows, update."),
        ],
        "tech": [
            "Installs Smart Import: Products, Paste from Excel and the Smart Import engine with it",
            "Import can't start while the key columns are not chosen",
            "Every import kept as a job, with its file and its errors",
            EVERYWHERE,
        ],
        "related": [
            ("Export with Pictures", "Export the products to Excel, change them, update them back with this key."),
        ],
        "faq": [
            ("What happens to a row that matches no product?",
             "With &ldquo;Update the existing records only&rdquo; it is listed and nothing is created."),
            ("Can the name or the internal reference be changed by the file?",
             "No. They are the key: they are kept as they are."),
            NO_ONLINE,
        ],
        "banner_tagline": "Update products by internal reference and name together.",
        "banner_points": ["Two-column matching key", "Conflicts listed, not imported", "No duplicate products"],
        "banner_shot": "si_update_01_preview.png",
    },

    # ------------------------------------------------------------- export
    "cux_export_images": {
        "title": "Export with Pictures",
        "kicker": "EXCEL EXPORT &middot; REAL PICTURES",
        "subtitle": "The Excel export of the lists writes the pictures of image fields as pictures in their "
                    "cells &mdash; not as base64 text.",
        "intro": "Export products, contacts or any record with an image field: each picture is placed in its "
                 "cell, and the extra media of a product sit side by side on its row. The fields are chosen in "
                 "the usual export dialog and saved as export templates.",
        "stats": [("512 px", "pictures by default"), ("5000", "pictures per file"), ("0", "base64 text")],
        "pain_title": "The standard export turns pictures into unreadable text",
        "pain_intro": "Exporting an image field gives cells full of base64 characters, and a row per extra image.",
        "without": [
            "Cells full of base64 text instead of pictures",
            "One row per extra image, the record split over many rows",
            "Product catalogs rebuilt by hand in Excel",
        ],
        "with": [
            "Each picture placed in its cell",
            "Extra media side by side on the row of their record",
            "A catalog in Excel in one export",
        ],
        "features_title": "What changes in the export",
        "features": [
            ("&#128444;&#65039;", "Image fields", "Product images, contact pictures and any custom image field are "
             "written as pictures."),
            ("&#128444;&#65039;", "Extra media", "The images of a one2many (extra product media) are side by side "
             "in the cell of their record; the main image is not repeated."),
            ("&#9881;&#65039;", "Size settings", "Medium copies (512 px) by default, original size on demand, at "
             "most 5000 pictures per file (system parameters)."),
            ("&#128190;", "Export templates", "Fields chosen in the standard export dialog, templates kept."),
            ("&#128196;", "CSV unchanged", "Only the Excel format writes pictures."),
            ("&#128260;", "Round trip", "Smart Import reads such a file back to update the records."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo products.",
        "screens": [
            {"kicker": "EXPORT", "title": "Pick the image fields in the usual export dialog",
             "text": "Nothing new to learn: choose the fields, the Excel format, export.",
             "images": ["export_01_dialog.png"]},
            {"kicker": "RESULT", "title": "A catalog with its pictures",
             "text": "Each product image is a picture in its cell (opened here in Online Spreadsheet).",
             "images": ["export_02_result.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Select records", "In any list, select the records and click <b>Export</b>."),
            ("Choose the fields", "Add the image fields (Image, Extra Product Media &rsaquo; Image...)."),
            ("Export to Excel", "Open the file: the pictures are in their cells."),
        ],
        "tech": [
            "System parameter <code>cux_export_images.picture_size</code> (0 = original size)",
            "System parameter <code>cux_export_images.max_pictures</code> (default 5000)",
            "Depends only on the web client: works on every model",
            EVERYWHERE,
        ],
        "related": [
            ("Smart Import: Products / Product Updates", "Change the exported file and import it back."),
            ("Paste from Excel", "Paste cells from Excel into any document."),
        ],
        "faq": [
            ("Which programs show the pictures?", "Excel, WPS and LibreOffice: the pictures are standard pictures "
             "placed on their cells."),
            ("Is the CSV export changed?", "No, only the Excel format."),
            NO_ONLINE,
        ],
        "banner_tagline": "The Excel export writes product images as real pictures.",
        "banner_points": ["Pictures in their cells", "Extra media on the same row", "Standard export dialog"],
        "banner_shot": "export_02_result.png",
    },

    # --------------------------------------------------------- spreadsheet
    "cux_spreadsheet": {
        "title": "Online Spreadsheet",
        "kicker": "EXCEL ATTACHMENTS, EDITED ONLINE",
        "subtitle": "Open the Excel attachments of any document in the browser, edit them together, save them "
                    "back as a new file &mdash; the original file is kept.",
        "intro": "Built on the spreadsheet engine of Odoo Community (o-spreadsheet). Click an .xlsx attachment in "
                 "the chatter: it opens online, several users edit it at the same time, versions are kept, and "
                 "the result is saved as a new attachment of the document.",
        "stats": [("Live", "co-editing through the bus"), ("Versions", "kept and restorable"),
                  ("0", "original file overwritten by mistake")],
        "pain_title": "Download, edit, upload again &mdash; and lose track of versions",
        "pain_intro": "Excel attachments are downloaded, edited on a laptop and sent back by mail. Nobody knows "
                      "which copy is the right one.",
        "without": [
            "Download, edit, upload a new copy for every change",
            "Two people editing two different copies",
            "The original template overwritten",
            "WPS cell pictures and Chinese number formats lost",
        ],
        "with": [
            "Click the attachment: it opens online",
            "Several users edit live, with their selections shown",
            "Save as a new file (v2, v3...) or replace, a copy is kept",
            "WPS DISPIMG pictures and 年/月/日, &yen; formats understood",
        ],
        "features_title": "A spreadsheet on every document",
        "features": [
            ("&#128206;", "From the chatter", "An .xlsx attachment opens online; the first opening makes a "
             "spreadsheet of it, the next ones open the same one."),
            ("&#128101;", "Live co-editing", "Every change is saved at once and shown to the others with their "
             "selections; concurrent changes are merged."),
            ("&#128274;", "Access of the document", "Who may read the document may open it, who may modify the "
             "document may edit it; others get a read-only preview."),
            ("&#128336;", "Versions", "Kept when somebody starts editing, every half hour and before a restore; "
             "named versions on demand."),
            ("&#128190;", "Save back", "Download as .xlsx, save as a new attachment (name_v2.xlsx) or replace the "
             "original after keeping a copy."),
            ("&#128202;", "Insert Odoo data", "&ldquo;Insert in an Online Spreadsheet&rdquo; from list and pivot "
             "views: ODOO.LIST / PIVOT formulas that follow the records."),
            ("&#9888;&#65039;", "Honest conversion", "Opening a file lists what the online spreadsheet does not "
             "keep (fonts, some borders, comments...)."),
            ("&#127464;&#127475;", "Chinese files", "Text that looks like a number stays text, WPS pictures are "
             "shown, Chinese number and date formats are understood."),
            ("&#128450;&#65039;", "Spreadsheet menu", "&ldquo;Online Spreadsheets&rdquo; shows them as cards with "
             "a picture of their content; new blank ones and Excel imports there."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 Community with its demo data.",
        "screens": [
            {"kicker": "CHATTER", "title": "Edit online from the attachment",
             "text": "Click the card of an .xlsx attachment, or <b>Edit online</b> in its menu.",
             "images": ["sheet_01_chatter.png"]},
            {"kicker": "EDITOR", "title": "The full spreadsheet editor, on the document",
             "text": "Formulas, formats, charts and pictures, with the save status and the other editors at the "
                     "top. <b>Back</b> returns to the document.",
             "images": ["sheet_02_editor.png"]},
            {"kicker": "VERSIONS", "title": "Every version kept",
             "text": "Show an older version read-only and put it back; the current content is kept first.",
             "images": ["sheet_03_versions.png"]},
            {"kicker": "OVERVIEW", "title": "All spreadsheets at a glance",
             "text": "The Online Spreadsheets menu lists the spreadsheets one may open, as cards.",
             "images": ["sheet_04_list.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Open the attachment", "Click an .xlsx attachment in the chatter of any document."),
            ("Edit together", "Changes are saved at once and shown live to the other editors."),
            ("Save back", "Save as a new file, replace the original (a copy is kept), or download."),
        ],
        "tech": [
            "Built on the Community spreadsheet module (o-spreadsheet)",
            "Real-time collaboration through the Odoo bus",
            "Access follows the document of the attachment",
            "xlsx files corrected before conversion so data is not changed",
            "Invalid empty error styles of data validations removed on export",
            "Odoo 20, on-premise and Odoo.sh",
        ],
        "related": [
            ("Word Preview", "Preview the Word attachments of any document, in the same chatter."),
            ("Export with Pictures", "Export records with their images to Excel."),
        ],
        "faq": [
            ("Is the attachment changed when I edit?",
             "No. The editing never changes the attachment; you choose to save a new file or to replace it "
             "(a copy of the previous content is kept)."),
            ("Which files open online?", "Excel .xlsx files. The conversion lists what it does not keep."),
            ("Who can edit?", "Users who may modify the document; users who may only read it get a read-only "
             "preview and follow the changes."),
            NO_ONLINE,
        ],
        "banner_tagline": "Edit the Excel attachments of any document online, together.",
        "banner_points": ["Opens from the chatter", "Live co-editing & versions", "Original file always kept"],
        "banner_shot": "sheet_02_editor.png",
    },

    # ------------------------------------------------------------ word
    "cux_doc_preview": {
        "title": "Word Preview",
        "kicker": "DOC &middot; DOCX &middot; WPS IN THE BROWSER",
        "subtitle": "Preview the Word attachments of any document in the browser &mdash; no download, nothing "
                    "changed in the file.",
        "intro": "Click a .docx or .doc attachment in the chatter: it opens in a read-only preview. .docx files "
                 "are drawn in the browser; old .doc files are shown as laid out in Word when LibreOffice is "
                 "installed on the server, or as text without it.",
        "stats": [("1 click", "from the chatter"), (".doc .docx .wps", "previewed"), ("0", "scripts in the preview")],
        "features_title": "What it does",
        "features": [
            ("&#128196;", ".docx in the browser", "Drawn by docx-preview (bundled): nothing to install on the server."),
            ("&#128441;&#65039;", "Old .doc and .wps", "Converted to PDF by LibreOffice when installed, shown in the "
             "PDF viewer, cached 30 days per file content."),
            ("&#128221;", "Without LibreOffice", "A .doc shows its text: paragraphs, tables, page breaks and headings."),
            ("&#128269;", "Real file type", "Files named .doc that are RTF or web pages are recognized by their content."),
            ("&#128274;", "Isolated preview", "A sandboxed frame without scripts that loads nothing from outside."),
            ("&#128208;", "Page view", "With LibreOffice, a .docx can also be shown exactly as printed."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with a sample Word file.",
        "screens": [
            {"kicker": "CHATTER", "title": "Preview from the attachment card",
             "text": "Click the card of a Word attachment, or <b>Preview</b> in its menu.",
             "images": ["word_01_chatter.png"]},
            {"kicker": "PREVIEW", "title": "The document as written",
             "text": "Headings, tables and pictures, read-only.",
             "images": ["word_02_preview.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Install", "Optionally install LibreOffice and CJK fonts on the server for .doc files."),
            ("Click the attachment", "On any document with a Word attachment."),
            ("Read", "The preview opens; download stays available as usual."),
        ],
        "tech": [
            "docx-preview (Apache-2.0) and JSZip (MIT) bundled, no CDN",
            "LibreOffice found on the PATH or set in <code>cux_doc_preview.soffice_path</code>",
            "<code>cux_doc_preview.timeout</code> (60 s) and <code>max_size_mb</code> (50) parameters",
            "Debian/Ubuntu: <code>apt install libreoffice-writer fonts-noto-cjk</code>",
            EVERYWHERE,
        ],
        "related": [
            ("Online Spreadsheet", "Open and edit the Excel attachments of the same documents."),
        ],
        "faq": [
            ("Do I need LibreOffice?", "No for .docx files. For old .doc and .wps files, LibreOffice gives the Word "
             "layout; without it their text is shown."),
            ("Is the file changed?", "No. The preview is read-only."),
            NO_ONLINE,
        ],
        "banner_tagline": "Preview Word attachments from the chatter.",
        "banner_points": [".docx drawn in the browser", ".doc via LibreOffice, or as text", "Sandboxed, read-only"],
        "banner_shot": "word_02_preview.png",
    },

    # ------------------------------------------------------------ list ux
    "cux_web_list_ux": {
        "title": "Sticky List Header",
        "kicker": "FROZEN HEADERS &middot; REMEMBERED WIDTHS",
        "subtitle": "Keep the column headers of order lines visible while scrolling, and keep the column widths "
                    "you set after a page reload.",
        "intro": "Two small things that save time all day: the line lists embedded in forms (sales, purchase, "
                 "invoices...) scroll inside the form with their header frozen, and the widths of columns you "
                 "resized by dragging are restored the next time.",
        "stats": [("Every", "line list of every form"), ("Per view", "widths remembered"), ("0", "configuration")],
        "features_title": "What it does",
        "features": [
            ("&#128204;", "Frozen header", "Line lists of forms keep their headers visible; a long list scrolls "
             "inside the form."),
            ("&#8596;&#65039;", "Widths remembered", "Columns resized by dragging keep their width after a reload."),
            ("&#128450;&#65039;", "Per list", "Stored per list view and per embedded list field, in the browser, like "
             "the optional columns."),
            ("&#9881;&#65039;", "Nothing to set up", "Install it: all lists are concerned."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo data.",
        "screens": [
            {"kicker": "STICKY HEADER", "title": "Scroll the lines, keep the headers",
             "text": "A quotation with many lines: the header stays at the top of the list.",
             "images": ["list_01_sticky.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Install", "No setting."),
            ("Resize", "Drag the border of a column."),
            ("Reload", "The width is still there."),
        ],
        "tech": [
            "Front-end only: no database change",
            "Widths kept in the browser storage, per list",
            EVERYWHERE,
        ],
        "related": [
            ("Chatter Panel", "A narrower, resizable and collapsible side chatter."),
        ],
        "faq": [
            ("Are widths shared between users?", "No, they are kept in each browser, like the optional columns."),
            ("Does it apply to the main list views?", "Widths: yes, for every list. The frozen header is for the "
             "line lists embedded in forms."),
            NO_ONLINE,
        ],
        "banner_tagline": "Frozen headers in order lines, column widths remembered.",
        "banner_points": ["Header stays visible", "Widths kept after reload", "No configuration"],
        "banner_shot": "list_01_sticky.png",
    },

    # ------------------------------------------------------------ chatter
    "web_chatter_panel": {
        "title": "Chatter Panel",
        "kicker": "MORE ROOM FOR YOUR FORMS",
        "subtitle": "A narrower, draggable and collapsible side chatter on form views.",
        "intro": "On wide screens Odoo 20 shows the chatter as a side panel at least 530 px wide, which grows "
                 "with the window. This module starts it at 400 px, lets you drag its edge, and collapses it "
                 "to a slim strip with one click.",
        "stats": [("400 px", "initial width"), ("320 px", "minimum width"), ("1 click", "collapse / expand")],
        "features_title": "What it does",
        "features": [
            ("&#8596;&#65039;", "Draggable", "Drag the left edge to resize the chatter (320 to 900 px)."),
            ("&#11013;&#65039;", "Collapsible", "A button collapses the discussion area to a slim strip on the "
             "right, to reopen it."),
            ("&#128190;", "Remembered", "Width and collapsed state kept per browser."),
            ("&#128421;&#65039;", "Only where useful", "Applies to forms with a side chatter (1400 px and wider); "
             "below that, the bottom chatter is untouched."),
        ],
        "screens_intro": "Screenshots taken on Odoo 20 with its demo data, on a 1600 px wide window.",
        "screens": [
            {"kicker": "PANEL", "title": "A narrower chatter, resizable",
             "text": "The form gets more room; drag the edge to adjust.",
             "images": ["chatter_01_panel.png"]},
            {"kicker": "COLLAPSED", "title": "The whole width for the form",
             "text": "Collapse the chatter to a strip; one click brings it back.",
             "images": ["chatter_02_collapsed.png"]},
        ],
        "steps_title": "Three steps",
        "steps": [
            ("Install", "No setting."),
            ("Drag", "Resize the chatter by its left edge."),
            ("Collapse", "Hide it when you need the room."),
        ],
        "tech": [
            "Front-end only: no database change",
            "Width and state kept in the browser storage",
            EVERYWHERE,
        ],
        "related": [
            ("Sticky List Header", "Frozen headers in order lines and remembered column widths."),
        ],
        "faq": [
            ("Does it change the bottom chatter of small screens?", "No, only the side chatter of wide screens."),
            NO_ONLINE,
        ],
        "banner_tagline": "A narrower, draggable, collapsible side chatter.",
        "banner_points": ["Starts at 400 px", "Drag to resize", "Collapse in one click"],
        "banner_shot": "chatter_01_panel.png",
    },
}
