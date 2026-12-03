import { onWillUnmount, useListener } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { ListRenderer } from "@web/views/list/list_renderer";
import { isTablePaste } from "./clipboard";
import { PasteDialog } from "./paste_dialog";
import { makeLinesTarget, makeRecordsTarget } from "./paste_targets";

const PASTE_CONTROL_NAME = "cux_paste_control";
const PASTE_CONTEXT_KEY = "cux_paste_from_excel";

/**
 * Opens the paste dialog of the list view displayed with a given view config
 * (the cog menu item of the control panel has no access to the renderer).
 *
 * @type {WeakMap<object, () => void>}
 */
export const pasteHandlers = new WeakMap();

export function getPastableListModels() {
    return session.cux_paste_list_models || [];
}

patch(ListRenderer.prototype, {
    setup() {
        super.setup();
        this.cuxDialog = useService("dialog");
        const mode = this.cuxPasteMode;
        if (mode === "lines") {
            // the "Add a line" row renders the create controls: the paste
            // control goes through add(), recognized by its context
            this.controls = [
                ...this.controls,
                {
                    type: "create",
                    name: PASTE_CONTROL_NAME,
                    string: _t("Paste from Excel"),
                    context: { [PASTE_CONTEXT_KEY]: true },
                },
            ];
        }
        if (mode) {
            useListener(() => this.rootRef(), "paste", (ev) => this.cuxOnPaste(ev));
        }
        if (mode === "records" && this.env.config) {
            const config = this.env.config;
            const handler = () => this.cuxOpenPasteDialog("");
            pasteHandlers.set(config, handler);
            onWillUnmount(() => {
                if (pasteHandlers.get(config) === handler) {
                    pasteHandlers.delete(config);
                }
            });
            // nothing is focused in a list view after a click on a row or on
            // the page: a paste then targets the document body
            useListener(document, "paste", (ev) => {
                if (ev.target === document.body && !document.querySelector(".modal")) {
                    this.cuxOnPaste(ev);
                }
            });
        }
    },

    /**
     * "lines" for the one2many lines of a document, "records" for the list
     * view of a model allowed in the settings, false otherwise.
     */
    get cuxPasteMode() {
        const list = this.props.list;
        if (this.isX2Many) {
            const fieldName = this.props.nestedKeyOptionalFieldsData?.field;
            const parent = list._parent;
            if (!fieldName || !parent || !list.config?.relationField) {
                return false;
            }
            return parent.fields[fieldName]?.type === "one2many" ? "lines" : false;
        }
        if (!this.activeActions.create || !list.resModel) {
            return false;
        }
        return getPastableListModels().includes(list.resModel) ? "records" : false;
    },

    get cuxCanPasteNow() {
        const mode = this.cuxPasteMode;
        if (mode === "lines") {
            return Boolean(
                this.canCreate && !this.props.readonly && this.props.list._parent.isInEdition
            );
        }
        return Boolean(mode);
    },

    cuxOnPaste(ev) {
        if (!this.cuxCanPasteNow || !ev.clipboardData) {
            return;
        }
        const text = ev.clipboardData.getData("text/plain") || "";
        const html = ev.clipboardData.getData("text/html") || "";
        if (!isTablePaste(text, html)) {
            // a single value or a paragraph: pasted into the focused field as usual
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        this.cuxOpenPasteDialog(text);
    },

    cuxOpenPasteDialog(text = "") {
        const mode = this.cuxPasteMode;
        if (!mode) {
            return;
        }
        let title = "";
        if (mode === "records") {
            try {
                title = this.env.config.getDisplayName?.() || "";
            } catch {
                title = "";
            }
        }
        const target = mode === "lines" ? makeLinesTarget(this) : makeRecordsTarget(this, title);
        if (!target.candidates.length) {
            this.notificationService.add(
                _t("This list has no editable column for pasted cells."),
                { type: "warning" }
            );
            return;
        }
        this.cuxDialog.add(PasteDialog, { title: target.title, text, target });
    },

    add(params) {
        if (params?.context?.[PASTE_CONTEXT_KEY]) {
            this.cuxOpenPasteDialog("");
            return;
        }
        return super.add(...arguments);
    },
});
