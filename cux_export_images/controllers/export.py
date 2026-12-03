import io
import json

from PIL import Image as PILImage

from odoo.http import request, route

from odoo.addons.web.controllers.export import ExcelExport, ExportXlsxWriter, GroupExportXlsxWriter

from ..models.base import PICTURES_CONTEXT, ExportPictures

BOX = 80  # pixels: the size of a picture in its cell
PAD = 4  # pixels around the pictures of a cell
MAX_COLUMN_PX = 1700  # Excel: 255 characters
FORMATS = {"PNG": "png", "JPEG": "jpg", "GIF": "gif", "BMP": "bmp"}  # placed as they are by xlsxwriter
DEFAULT_SIZE = 512
DEFAULT_MAX_PICTURES = 5000


class PictureWriterMixin:
    """Write the :class:`ExportPictures` of a row as pictures in their cell,
    side by side, and make the rows and columns of pictures big enough."""

    def _cux_setup(self, max_pictures):
        self.pictures_left = max_pictures
        self.picture_widths = {}  # column -> pixels

    def _cux_picture_row(self, row, values):
        if any(isinstance(value, ExportPictures) and value for value in values):
            self.worksheet.set_row(row, (BOX + 2 * PAD) * 0.75)  # points

    def write_cell(self, row, column, cell_value):
        if isinstance(cell_value, ExportPictures):
            return self._cux_write_pictures(row, column, cell_value)
        return super().write_cell(row, column, cell_value)

    def _cux_write_pictures(self, row, column, pictures):
        _ = request.env._
        x, notes, skipped = PAD, [], 0
        for index, data in enumerate(pictures):
            if self.pictures_left <= 0:
                notes.append(_("Too many pictures: the file holds the first ones only, export fewer records."))
                break
            picture = self._cux_picture(data)
            if not picture:
                skipped += 1
                continue
            data, ext, (width, height), (x_dpi, y_dpi) = picture
            scale = min(BOX / width, BOX / height)
            if x + width * scale + PAD > MAX_COLUMN_PX:
                notes.append(_("%s more pictures are not in the file.", len(pictures) - index))
                break
            self.worksheet.insert_image(row, column, f"picture.{ext}", {
                "image_data": io.BytesIO(data),
                "x_scale": scale * x_dpi / 96,
                "y_scale": scale * y_dpi / 96,
                "x_offset": round(x),
                "y_offset": round(PAD + (BOX - height * scale) / 2),
                "object_position": 1,  # moved and sized with the cells: sorting and filtering keep them
            })
            self.pictures_left -= 1
            x += width * scale + PAD
        if skipped:
            notes.insert(0, _("%s pictures in a format Excel can't show.", skipped))
        if notes:
            self.write(row, column, " ".join(notes), self.base_style)
        self.picture_widths[column] = max(self.picture_widths.get(column, 0), x)

    def _cux_picture(self, data):
        """``(bytes, extension, size, dpi)`` of a picture xlsxwriter can place,
        converted to PNG when it is in another format (WebP...)."""
        try:
            with PILImage.open(io.BytesIO(data)) as image:
                size, kind = image.size, image.format
                # the resolution xlsxwriter reads to size the picture: pHYs of a PNG, JFIF of a JPEG
                dpi = image.info.get("dpi") if kind == "PNG" else None
                if kind == "JPEG":
                    unit, density = image.info.get("jfif_unit"), image.info.get("jfif_density")
                    dpi = density if unit == 1 else tuple(value * 2.54 for value in density) if unit == 2 else None
                if kind not in FORMATS:
                    out = io.BytesIO()
                    image.save(out, "PNG")
                    data, kind, dpi = out.getvalue(), "PNG", None
        except (ValueError, OSError):
            return None
        if not size[0] or not size[1]:
            return None
        x_dpi, y_dpi = (dpi if dpi and len(dpi) == 2 else (96, 96))
        return data, FORMATS[kind], size, (float(x_dpi) or 96, float(y_dpi) or 96)

    def close(self):
        for column, pixels in self.picture_widths.items():
            header = self.columns_headers[column] if column < len(self.columns_headers) else ""
            text = sum(2 if ord(char) > 0x2E80 else 1 for char in header) + 2  # characters
            width = max(pixels + PAD, BOX + 2 * PAD) / 7  # characters of the default font
            self.worksheet.set_column(column, column, min(max(width, min(text, 30)), 255))
        super().close()


class PictureXlsxWriter(PictureWriterMixin, ExportXlsxWriter):

    def __init__(self, fields, columns_headers, max_pictures=DEFAULT_MAX_PICTURES):
        super().__init__(fields, columns_headers)
        self._cux_setup(max_pictures)

    def write_row(self, row, values):
        self._cux_picture_row(row, values)
        for column, value in enumerate(values):
            self.write_cell(row, column, value)


class PictureGroupXlsxWriter(PictureWriterMixin, GroupExportXlsxWriter):

    def __init__(self, fields, columns_headers, max_pictures=DEFAULT_MAX_PICTURES):
        super().__init__(fields, columns_headers)
        self._cux_setup(max_pictures)

    def _write_row(self, row, column, data):
        self._cux_picture_row(row, data)
        return super()._write_row(row, column, data)


class CuxExcelExport(ExcelExport):
    """The Excel export of the lists writes the pictures of image fields."""

    @route()
    def web_export_xlsx(self, data):
        params = json.loads(data)
        params["context"] = dict(params.get("context") or {}, **{PICTURES_CONTEXT: {"size": self._cux_picture_size()}})
        return super().web_export_xlsx(json.dumps(params))

    def _cux_picture_size(self):
        size = request.env["ir.config_parameter"].sudo().get_int("cux_export_images.picture_size", DEFAULT_SIZE)
        return max(size, 0)

    def _cux_max_pictures(self):
        return request.env["ir.config_parameter"].sudo().get_int(
            "cux_export_images.max_pictures", DEFAULT_MAX_PICTURES,
        ) or DEFAULT_MAX_PICTURES

    def from_data(self, fields, columns_headers, rows):
        with PictureXlsxWriter(fields, columns_headers, self._cux_max_pictures()) as writer:
            for row_index, row in enumerate(rows):
                writer.write_row(row_index + 1, row)
        return writer.value

    def from_group_data(self, fields, columns_headers, groups):
        with PictureGroupXlsxWriter(fields, columns_headers, self._cux_max_pictures()) as writer:
            x, y = 1, 0
            for group_name, group in groups.children.items():
                x, y = writer.write_group(x, y, group_name, group)
        return writer.value
