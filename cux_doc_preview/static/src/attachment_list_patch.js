import { AttachmentList } from "@mail/core/common/attachment_list";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

export const WORD_MIMETYPES = [
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/wps-office.doc",
    "application/wps-office.docx",
    "application/wps-office.wps",
];
export const WORD_EXTENSIONS = [".doc", ".docx", ".wps"];

/**
 * @param {import("models").Attachment} attachment
 */
export function isWordAttachment(attachment) {
    const name = (attachment.name || "").toLowerCase();
    return (
        WORD_MIMETYPES.includes(attachment.mimetype) ||
        WORD_EXTENSIONS.some((extension) => name.endsWith(extension))
    );
}

/**
 * Word attachments (.doc, .docx, .wps) open in a preview: a click on the card,
 * the button shown on hover, or the actions menu on mobile.
 */
patch(AttachmentList.prototype, {
    setup() {
        super.setup();
        this.cuxWordActionService = useService("action");
    },

    /**
     * @param {import("models").Attachment} attachment
     */
    canPreviewWord(attachment) {
        return (
            !attachment.uploading &&
            !this.env.inComposer &&
            attachment.type !== "url" &&
            Boolean(attachment.id > 0) &&
            isWordAttachment(attachment)
        );
    },

    /**
     * @param {import("models").Attachment} attachment
     */
    onClickPreviewWord(attachment) {
        return this.cuxWordActionService.doAction({
            type: "ir.actions.client",
            tag: "cux_word_preview",
            name: attachment.name,
            params: { attachment_id: attachment.id },
        });
    },

    onClickAttachment(attachment) {
        if (!this.props.isSelecting && this.canPreviewWord(attachment)) {
            return this.onClickPreviewWord(attachment);
        }
        return super.onClickAttachment(attachment);
    },

    getActions(attachment, duplicates) {
        const actions = super.getActions(...arguments);
        if (this.canPreviewWord(attachment)) {
            actions.unshift({
                label: _t("Preview"),
                icon: "visibility",
                onSelect: () => this.onClickPreviewWord(attachment),
            });
        }
        return actions;
    },
});
