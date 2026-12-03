import re

from odoo import models

CHANNEL_RE = re.compile(r"^cux_spreadsheet_(\d+)$")


class IrWebsocket(models.AbstractModel):
    _inherit = "ir.websocket"

    def _build_bus_channel_list(self, channels):
        """An editor listens to ``cux_spreadsheet_<id>``: the changes of the
        other editors of that spreadsheet, when the user may read it."""
        channels = list(channels)
        sheet_ids = []
        for channel in list(channels):
            match = isinstance(channel, str) and CHANNEL_RE.match(channel)
            if match:
                channels.remove(channel)
                sheet_ids.append(int(match.group(1)))
        if sheet_ids and self.env.uid:
            sheets = self.env["cux.spreadsheet"].browse(sheet_ids).exists()
            channels.extend(sheets._filtered_access("read"))
        return super()._build_bus_channel_list(channels)
