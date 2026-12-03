{
    "name": "Smart Import: Purchase Orders | Vendor Quotation (Excel/PDF/Word) to RFQ",
    "version": "20.0.1.0.0",
    "category": "Supply Chain/Purchase",
    "summary": "Turn a vendor's quotation (Excel, Word or PDF) into a draft request for quotation.",
    "description": """
Smart Import: Purchase Orders
=============================

"Smart Import" in the gear menu of the requests for quotation and purchase
orders: choose the quotation a vendor sent, in its own layout (Excel, CSV,
Word or a PDF printed from a program).

* The vendor, the vendor's quotation number and the delivery date are read
  above the table ("供应商：", "报价单号：", "Quotation No:", ...); the vendor
  is found by name, also in the letterhead, and the choice made by hand is
  remembered.
* The lines are matched like "Paste from Excel": products by code, barcode or
  name (names learned per vendor), quantities, units, prices and discounts.
* The total of the file is compared with the total of the new order.
* The file and its notes are kept in the chatter of the order. The order is a
  draft: nothing is confirmed or sent.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["cux_smart_import", "purchase"],
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
