import json

from werkzeug.datastructures import FileStorage

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.http.stream import content_disposition


class CuxSpreadsheetController(http.Controller):

    @http.route("/cux_spreadsheet/xlsx", type="http", auth="user", methods=["POST"], readonly=True)
    def download_xlsx(self, spreadsheet_id, files, **kw):
        """Download the spreadsheet as an xlsx file (``files`` is the JSON of
        ``model.exportXLSX().files``)."""
        sheet = request.env["cux.spreadsheet"].browse(int(spreadsheet_id)).exists()
        if not sheet:
            raise request.not_found()
        sheet.check_access("read")
        files = json.load(files) if isinstance(files, FileStorage) else json.loads(files)
        content = sheet._make_xlsx(files)
        return request.make_response(content, headers=[
            ("Content-Length", len(content)),
            ("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Disposition", content_disposition(sheet._xlsx_file_name())),
        ])

    @http.route("/cux_spreadsheet/<int:spreadsheet_id>/upload_image", type="http", auth="user",
                methods=["POST"])
    def upload_image(self, spreadsheet_id, ufile, **kw):
        """Store a picture inserted in the spreadsheet; return its url."""
        sheet = request.env["cux.spreadsheet"].browse(spreadsheet_id).exists()
        if not sheet:
            raise request.not_found()
        sheet.check_access("write")
        if not (ufile.mimetype or "").startswith("image/"):
            raise request.not_found()
        attachment = request.env["ir.attachment"].create({
            "name": ufile.filename,
            "raw": ufile.read(),
            "res_model": sheet._name,
            "res_id": sheet.id,
            "description": "cux_spreadsheet:image",
        })
        return request.make_json_response({"path": f"/web/image/{attachment.id}"})

    @http.route("/cux_spreadsheet/import_xlsx", type="http", auth="user", methods=["POST"])
    def import_xlsx(self, **kw):
        """Make an online spreadsheet of an uploaded Excel file (the "Import
        Excel" button). Return ``{"spreadsheet_id"}``, or ``{"message"}`` when
        the file can't be imported."""
        files = request.httprequest.files.getlist("ufile")
        if not files:
            return request.make_json_response({"message": request.env._("No file was sent.")})
        upload = files[0]
        try:
            with request.env.cr.savepoint():
                sheet_id = request.env["cux.spreadsheet"].import_xlsx_file(upload.filename, upload.read())
        except UserError as error:
            return request.make_json_response({"message": error.args[0]})
        return request.make_json_response({"spreadsheet_id": sheet_id})
