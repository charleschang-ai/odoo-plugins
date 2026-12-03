{
    "name": "Smart Import: Products | Import Products from Excel with Images",
    "version": "20.0.1.0.0",
    "category": "Sales/Sales",
    "summary": "Import products from any Excel or CSV file, with their pictures.",
    "description": """
Smart Import: Products
======================

"Smart Import" in the gear menu of the product lists (product templates and
product variants):

* any column layout: names, internal references, barcodes, prices, costs,
  categories, units, taxes, product types, descriptions, weights, tags;
* the pictures of the rows become the product images: floating pictures, WPS
  pictures embedded in cells and Excel 365 pictures placed in cells. With
  eCommerce, "Smart Import: eCommerce Product Media" adds the other pictures
  of the rows to the product media;
* "Update existing, create others": products are matched on their internal
  reference, barcode or name, so a price list or a picture catalog can update
  the existing products.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["cux_smart_import", "product"],
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
