import base64
import io
import re

from PIL import Image as PILImage

from odoo import fields, models
from odoo.exceptions import UserError
from odoo.orm.models import fix_import_export_id_paths
from odoo.tools.image import image_process
from odoo.tools.mimetypes import guess_mimetype

# context key of an export with pictures: {"size": max width of a picture, 0 for the original}
PICTURES_CONTEXT = "cux_export_pictures"
_SIZE_RE = re.compile(r"^(.*?)(\d+)$")


class ExportPictures(list):
    """A cell of an export with pictures: the bytes of its pictures.

    The value of an image field, or the images of the lines of a one2many
    (the extra media of a product...) merged into the row of their record.
    """


class Base(models.AbstractModel):
    _inherit = "base"

    def export_data(self, fields_to_export):
        """With ``cux_export_pictures`` in the context, the values of the
        image fields are :class:`ExportPictures`, and the images of the lines
        of a one2many go to the row of their record instead of a row each."""
        options = self.env.context.get(PICTURES_CONTEXT)
        if not options:
            return super().export_data(fields_to_export)
        paths = [fix_import_export_id_paths(name) for name in fields_to_export]
        columns = self._cux_picture_columns(paths, int(options.get("size") or 0))
        if not columns:
            return super().export_data(fields_to_export)
        names = list(fields_to_export)
        for index, info in columns.items():
            if info["variant"]:
                names[index] = "/".join(paths[index][:-1] + [info["variant"]])
        merged = sorted(index for index, info in columns.items() if info["merge"])
        if merged:
            names.append(".id")  # the main row of each record
        result = super().export_data(names)
        lines = result["datas"]
        for line in lines:
            for index, info in columns.items():
                line[index] = self._cux_pictures(line[index], info)
        if merged:
            result["datas"] = self._cux_merge_pictures(lines, merged, set(columns) - set(merged))
        return result

    def _cux_picture_columns(self, paths, size):
        """The columns of images: ``{index: {"merge", "variant", "resize"}}``.

        ``merge``: images of the lines of a one2many/many2many whose other
        exported subfields are images too, merged into the row of the record;
        ``variant``: the smaller image field the pictures are read from
        (``image_512`` for ``image_1920``); ``resize``: the size the other
        pictures are reduced to.
        """
        columns, others = {}, set()
        for index, path in enumerate(paths):
            model, many, picture = self, False, None
            for depth, name in enumerate(path):
                field = model._fields.get(name.partition("@")[0]) if name not in (".id", "id") else None
                if field is None:
                    break
                if depth < len(path) - 1:
                    if not field.relational:
                        break
                    many = many or field.type in ("one2many", "many2many")
                    model = self.env[field.comodel_name]
                elif self._cux_is_picture_field(model, field):
                    picture = (model, field)
            if not picture:
                others.add(path[0])
                continue
            variant = self._cux_picture_variant(*picture, size)
            columns[index] = {
                "merge": many and path[0],
                "variant": variant,
                "resize": 0 if variant and picture[0]._fields[variant].max_width <= size * 2 else size,
                "custom": not isinstance(picture[1], fields.Image),
            }
        for info in columns.values():
            # another subfield of the lines (their names...) keeps the rows of the lines
            info["merge"] = bool(info["merge"]) and info["merge"] not in others
        return columns

    def _cux_is_picture_field(self, model, field):
        if field.type != "binary":
            return False
        return isinstance(field, fields.Image) or getattr(field, "manual", False) or field.name.startswith("x_")

    def _cux_picture_variant(self, model, field, size):
        """The smallest image field of ``model`` at least ``size`` wide that is
        a reduced copy of ``field`` (``image_512`` of ``image_1920``)."""
        if not size or not isinstance(field, fields.Image):
            return False
        if field.max_width and field.max_width <= size:
            return False
        match = _SIZE_RE.match(field.name)
        candidates = []
        for name, other in model._fields.items():
            if name == field.name or not isinstance(other, fields.Image) or not other.max_width:
                continue
            if other.max_width < size or (field.max_width and other.max_width >= field.max_width):
                continue
            related = other.related.split(".") if isinstance(other.related, str) else list(other.related or ())
            same_kind = match and _SIZE_RE.match(name) and _SIZE_RE.match(name).group(1) == match.group(1)
            if related == [field.name] or same_kind:
                candidates.append((other.max_width, name))
        return min(candidates)[1] if candidates else False

    def _cux_pictures(self, value, info):
        """The exported value of an image field: an :class:`ExportPictures`,
        or the standard value for a custom binary field that is no image."""
        if not value or isinstance(value, ExportPictures):
            return value or ""
        try:
            data = base64.b64decode(value)
        except (TypeError, ValueError):
            return value
        if info["custom"] and not guess_mimetype(data, "").startswith("image/"):
            return value
        if info["resize"]:
            data = self._cux_reduce_picture(data, info["resize"])
        return ExportPictures([data])

    def _cux_reduce_picture(self, data, size):
        try:
            with PILImage.open(io.BytesIO(data)) as image:
                if max(image.size) <= size * 1.5:
                    return data
            return image_process(data, size=(size, size)) or data
        except (UserError, ValueError, OSError):
            return data  # an SVG...: the writer says it is not a picture it can place

    def _cux_merge_pictures(self, lines, merged, single):
        """Move the pictures of the rows of the lines of a record to its main
        row (its ``.id``, the last column, is set), and drop the rows left
        empty. A picture already in another image column of the row (the
        main image eCommerce keeps as first media) is not repeated."""
        result, main = [], None
        for line in lines:
            if line[-1] != "" or main is None:
                main = line
                for index in merged:
                    if main[index]:
                        main[index] = self._cux_new_pictures(main, main[index], single)
                result.append(line)
            else:
                for index in merged:
                    if line[index]:
                        pictures = self._cux_new_pictures(main, line[index], single)
                        main[index] = ExportPictures(list(main[index] or []) + pictures)
                        line[index] = ""
                if any(value != "" for value in line[:-1]):
                    result.append(line)
            line.pop()
        return result

    def _cux_new_pictures(self, main, pictures, single):
        known = {data for index in single if main[index] for data in main[index]}
        return ExportPictures(data for data in pictures if data not in known)
