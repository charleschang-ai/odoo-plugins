{
    "name": "Smart Import: Product Updates | Bulk Update Products from Excel",
    "version": "20.0.1.0.0",
    "category": "Sales/Sales",
    "summary": "Update products from any Excel file, finding them by their internal reference "
               "and their name together.",
    "description": """
Smart Import: Product Updates
=============================

Update the products from a customer's or a vendor's file with "Smart Import"
(gear menu of the product lists), whatever its columns:

* "Internal Reference + Name": a row updates the product that has both its
  internal reference and its name. Names are compared without spaces, case
  and full-width / half-width differences ("（计价单位：台）" is
  "(计价单位: 台)"). The internal reference and the name of the product are
  kept as they are.
* A row whose internal reference is the one of a product with another name,
  or whose name is the one of a product with another internal reference, is
  not imported: it is listed with the product it conflicts with. No product
  is created twice.
* "Update the existing records only": the rows that match no product are
  listed, nothing is created.
* "Smart Import" can't be applied while the columns of the key are not
  chosen.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["cux_smart_import_product"],
    "data": [
        "views/smart_import_job_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "cux_smart_import_product_update/static/src/**/*",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
