import { Component, proxy, t, useProps, xml } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { ResizablePanel } from "@web/core/resizable_panel/resizable_panel";

export const DEFAULT_WIDTH = 400;
export const MIN_WIDTH = 320;
export const MAX_WIDTH = 900;

const LS_WIDTH = "web_chatter_panel.width";
const LS_COLLAPSED = "web_chatter_panel.collapsed";

function lsGet(key) {
    try {
        return browser.localStorage.getItem(key);
    } catch {
        return null;
    }
}

function lsSet(key, value) {
    try {
        browser.localStorage.setItem(key, value);
    } catch {
        // storage unavailable (private mode, quota...): keep working, just
        // without persistence
    }
}

export function readStoredWidth() {
    const width = parseInt(lsGet(LS_WIDTH), 10);
    if (Number.isFinite(width) && width >= MIN_WIDTH && width <= MAX_WIDTH) {
        return width;
    }
    return DEFAULT_WIDTH;
}

/**
 * Wraps the native Odoo 20 side chatter (mail chatter rendered as an aside
 * column next to the form sheet) in a ResizablePanel so the user can:
 *  - drag the left edge to change its width (min 320px, remembered),
 *  - collapse/expand the whole discussion area with the top toggle button.
 *
 * The original chatter hook div is passed as default slot content by the
 * form compiler patch (form_compiler_patch.js).
 */
export class SiaraChatterAside extends Component {
    static template = xml`
        <ResizablePanel
            handleSide="'start'"
            minWidth="320"
            initialWidth="this.state.width"
            onResize.bind="this.onResize"
            class="this.panelClass"
        >
            <div class="asta_chatter_topbar d-flex align-items-center d-print-none"
                 t-att-class="{ 'd-none': this.state.collapsed }">
                <button type="button"
                        class="btn btn-link asta_chatter_toggle"
                        t-att-title="this.toggleLabel"
                        t-att-aria-label="this.toggleLabel"
                        t-on-click="this.toggle">
                    <i class="oi" role="img" t-att-data-icon="this.state.collapsed ? 'chevron_backward' : 'chevron_forward'"/>
                </button>
            </div>
            <div class="asta_chatter_body" t-att-class="{ 'd-none': this.state.collapsed }">
                <t t-call-slot="default"/>
            </div>
            <button type="button"
                    class="asta_chatter_expand_btn d-print-none"
                    t-if="this.state.collapsed"
                    t-att-title="this.expandLabel"
                    t-att-aria-label="this.expandLabel"
                    t-on-click="this.toggle">
                <i class="oi" data-icon="chevron_backward" role="img"/>
            </button>
        </ResizablePanel>
    `;

    static components = { ResizablePanel };
    props = useProps({
        slots: t.object().optional(),
    });

    setup() {
        this.state = proxy({
            width: readStoredWidth(),
            collapsed: lsGet(LS_COLLAPSED) === "1",
        });
    }

    get panelClass() {
        return (
            "o-mail-ChatterContainer o-mail-Form-chatter o-aside asta_chatter_aside w-print-100" +
            (this.state.collapsed ? " asta_collapsed" : "")
        );
    }

    get expandLabel() {
        return _t("Show the discussion");
    }

    get toggleLabel() {
        return this.state.collapsed ? this.expandLabel : _t("Hide the discussion");
    }

    onResize(width) {
        const rounded = Math.round(width);
        this.state.width = rounded;
        lsSet(LS_WIDTH, String(rounded));
    }

    toggle() {
        this.state.collapsed = !this.state.collapsed;
        lsSet(LS_COLLAPSED, this.state.collapsed ? "1" : "0");
    }
}
