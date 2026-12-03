{
    "name": "Smart Import: Sales Orders | Customer PO (Excel/PDF/Word) to Quotation",
    "version": "20.0.1.0.0",
    "category": "Sales/Sales",
    "summary": "Turn a customer's purchase order (Excel, Word or PDF) into a draft sales order.",
    "description": """
Smart Import: Sales Orders
==========================

"Smart Import" in the gear menu of the quotations and sales orders: choose
the purchase order a customer sent, in its own layout (Excel, CSV, Word or a
PDF printed from a program).

* The customer, the customer's order number and the delivery date are read
  above the table ("客户：", "PO Number:", "交货日期：", ...); the customer is
  found by name, and the choice made by hand is remembered.
* The lines are matched like "Paste from Excel": products by code, barcode or
  name (names learned per customer), quantities, units ("个", "pcs", "米"...),
  prices and discounts. Prices, taxes and descriptions are computed as when
  typing the lines by hand; the prices of the file are kept.
* The total of the file is compared with the total of the new order.
* The file and its notes are kept in the chatter of the order. The order is a
  draft quotation: nothing is confirmed.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["cux_smart_import", "sale"],
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
