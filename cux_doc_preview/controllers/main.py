import os

from odoo import http
from odoo.http import request
from odoo.http.stream import content_disposition

from ..tools.converter import ConversionError


class CuxDocPreviewController(http.Controller):

    @http.route([
        "/cux_doc_preview/pdf/<int:attachment_id>",
        "/cux_doc_preview/pdf/<int:attachment_id>/<string:checksum>",
    ], type="http", auth="user", methods=["GET"], readonly=True)
    def preview_pdf(self, attachment_id, checksum=None, **kw):
        """The PDF made by LibreOffice for the preview of a Word attachment
        (whoever may read the attachment may read it).

        ``checksum`` (of the source file) only makes a new URL when the file
        changes; it is in the path because the PDF viewer of Odoo does not
        decode a query string in the URL of the file it opens.
        """
        attachment = request.env["ir.attachment"].browse(attachment_id).exists()
        if not attachment:
            raise request.not_found()
        attachment.check_access("read")
        try:
            path, _checksum = attachment._cux_preview_pdf()
        except ConversionError:
            raise request.not_found() from None
        with open(path, "rb") as file:
            content = file.read()
        name = os.path.splitext(attachment.name or "document")[0] + ".pdf"
        return request.make_response(content, headers=[
            ("Content-Length", len(content)),
            ("Content-Type", "application/pdf"),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Disposition", content_disposition(name, "inline")),
            ("Cache-Control", "private, max-age=86400"),
        ])
