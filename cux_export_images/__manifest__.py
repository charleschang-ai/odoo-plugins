{
    "name": "Export with Pictures | Excel Export with Product Images",
    "version": "20.0.1.0.0",
    "category": "Productivity",
    "summary": "The Excel export of the lists writes the pictures of image fields, and the extra media of a "
               "record on its row.",
    "description": """
Export with Pictures
====================

The "Export" of the lists, in the Excel format, writes the pictures:

* an image field (the image of a product or a contact, a custom image
  field...) is a picture in its cell instead of a text in base64;
* the images of the lines of a one2many field (the extra media of a product,
  under "Extra Product Media" > "Image" in the list of fields...) are side by
  side in the cell of their record, on its row, instead of a row per image;
  the main image eCommerce keeps as first media is not repeated;
* the pictures are the medium-sized copies Odoo keeps (512 pixels, setting
  ``cux_export_images.picture_size``, 0 for the original size), at most 5000
  per file (``cux_export_images.max_pictures``).

The fields are chosen as before, in the export dialog, and saved as export
templates. The CSV export is unchanged. Smart Import reads such a file back:
export the records, change them in Excel or WPS, and import the file to update
them.
""",
    "author": "Don Shan",
    "maintainer": "Don Shan",
    "website": "",
    "support": "18438630181@163.com",
    "license": "LGPL-3",
    "depends": ["web"],
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": ["static/description/banner.png"],
    "price": 15,
    "currency": "USD",
}
