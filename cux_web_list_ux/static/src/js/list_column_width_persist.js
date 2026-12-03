import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { useDebounced } from "@web/core/utils/timing";
import { ListRenderer } from "@web/views/list/list_renderer";
import { onMounted, onPatched, onWillUnmount } from "@odoo/owl";

// Persist manually resized column widths across page reloads.
//
// The core width logic (useMagicColumnWidths) only keeps the widths of a
// resized column in component memory: they are lost on reload. This patch
// saves the header widths to the local storage when a resize ends, keyed per
// list view with the same identifier the core uses for optional columns
// (createViewKey), and re-applies them after each render. The core hook
// re-applies its own computed widths on every patch and whenever the
// available width changes, so the saved widths are re-applied right after,
// from hooks registered later than the core ones (hence running after them)
// and from a debounced ResizeObserver that fires after the core's one.

const STORAGE_PREFIX = "cux_column_widths,";

patch(ListRenderer.prototype, {
    setup() {
        super.setup();
        if (!this.useMagicColumnWidths) {
            return;
        }
        this.cuxWidthsKey = STORAGE_PREFIX + this.createViewKey();
        this._cuxSavedWidths = undefined;

        const originalOnStartResize = this.columnWidths.onStartResize;
        this.columnWidths.onStartResize = (ev) => {
            originalOnStartResize(ev);
            // The core stops a resize on pointerup/pointercancel/keydown:
            // save once the drag is over, after its own handler ran.
            const stopEvents = ["pointerup", "pointercancel", "keydown"];
            const onStop = () => {
                for (const type of stopEvents) {
                    window.removeEventListener(type, onStop);
                }
                browser.setTimeout(() => this.cuxSaveColumnWidths());
            };
            for (const type of stopEvents) {
                window.addEventListener(type, onStop);
            }
        };

        onMounted(() => this.cuxApplySavedColumnWidths());
        onPatched(() => this.cuxApplySavedColumnWidths());
        const applyDebounced = useDebounced(() => this.cuxApplySavedColumnWidths(), 300);
        const resizeObserver = new ResizeObserver(applyDebounced);
        onMounted(() => {
            if (this.tableRef()) {
                resizeObserver.observe(this.tableRef().parentNode);
            }
        });
        onWillUnmount(() => resizeObserver.disconnect());
    },

    cuxGetSavedColumnWidths() {
        if (this._cuxSavedWidths === undefined) {
            let widths = null;
            try {
                const raw = browser.localStorage.getItem(this.cuxWidthsKey);
                widths = raw ? JSON.parse(raw) : null;
            } catch {
                widths = null;
            }
            this._cuxSavedWidths = widths;
        }
        return this._cuxSavedWidths;
    },

    /**
     * Returns one entry per thead th: [th, key], where key identifies the
     * column (field name, or the column_group name) and is null for the
     * static cells (selector, open-form-view and actions columns).
     * Identifying columns by name — not by position — keeps the saved
     * widths valid when optional columns are toggled.
     */
    cuxHeaderEntries(table) {
        const columns = this.columns;
        const offset = this.hasSelectors ? 1 : 0;
        return [...table.querySelectorAll("thead th")].map((th, index) => {
            const column = columns[index - offset];
            return [th, column ? column.name || column.id : null];
        });
    },

    cuxSaveColumnWidths() {
        const table = this.tableRef();
        if (!table) {
            return;
        }
        const widths = {};
        for (const [th, key] of this.cuxHeaderEntries(table)) {
            if (key) {
                widths[key] = Math.round(th.getBoundingClientRect().width);
            }
        }
        if (!Object.keys(widths).length) {
            return;
        }
        this._cuxSavedWidths = widths;
        try {
            browser.localStorage.setItem(this.cuxWidthsKey, JSON.stringify(widths));
        } catch {
            // storage full or unavailable: widths simply won't persist
        }
    },

    cuxApplySavedColumnWidths() {
        const table = this.tableRef();
        if (!table || this.columnWidths.resizing) {
            return;
        }
        const widths = this.cuxGetSavedColumnWidths();
        if (!widths) {
            return;
        }
        let applied = false;
        for (const [th, key] of this.cuxHeaderEntries(table)) {
            const width = key && widths[key];
            if (width) {
                th.style.width = `${width}px`;
                applied = true;
            }
        }
        if (applied) {
            table.style.tableLayout = "fixed";
        }
    },
});
