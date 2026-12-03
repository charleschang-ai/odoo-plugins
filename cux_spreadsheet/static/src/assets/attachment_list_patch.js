import { AttachmentList } from "@mail/core/common/attachment_list";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

export const XLSX_MIMETYPES = [
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/wps-office.xlsx",
];

/**
 * @param {import("models").Attachment} attachment
 */
export function isXlsxAttachment(attachment) {
    return (
        XLSX_MIMETYPES.includes(attachment.mimetype) ||
        Boolean(attachment.name && attachment.name.toLowerCase().endsWith(".xlsx"))
    );
}

/**
 * Excel attachments open in the online spreadsheet: a click on the card, the
 * button shown on hover, or the actions menu on mobile.
 */
patch(AttachmentList.prototype, {
    setup() {
        super.setup();
        this.cuxActionService = useService("action");
        this.cuxOrm = useService("orm");
    },

    /**
     * @param {import("models").Attachment} attachment
     */
    canEditOnline(attachment) {
        return (
            !attachment.uploading &&
            !this.env.inComposer &&
            attachment.type !== "url" &&
            Boolean(attachment.id > 0) &&
            isXlsxAttachment(attachment)
        );
    },

    /**
     * @param {import("models").Attachment} attachment
     */
    async onClickEditOnline(attachment) {
        const action = await this.cuxOrm.call("cux.spreadsheet", "action_open_attachment", [
            attachment.id,
        ]);
        await this.cuxActionService.doAction(action);
    },

    onClickAttachment(attachment) {
        if (!this.props.isSelecting && this.canEditOnline(attachment)) {
            return this.onClickEditOnline(attachment);
        }
        return super.onClickAttachment(attachment);
    },

    getActions(attachment, duplicates) {
        const actions = super.getActions(...arguments);
        if (this.canEditOnline(attachment)) {
            actions.unshift({
                label: _t("Edit online"),
                icon: "edit",
                onSelect: () => this.onClickEditOnline(attachment),
            });
        }
        return actions;
    },
});
