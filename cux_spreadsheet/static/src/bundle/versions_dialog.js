import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { useService } from "@web/core/utils/hooks";

/**
 * The versions of a spreadsheet: save the current state under a name, look at
 * an older version, or put it back.
 */
export class CuxVersionsDialog extends Component {
    static template = "cux_spreadsheet.VersionsDialog";
    static components = { Dialog };

    props = useProps({
        spreadsheetId: t.number(),
        canEdit: t.boolean(),
        onSave: t.function(),
        onView: t.function(),
        onRestore: t.function(),
        close: t.function(),
    });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ versions: [], loading: true, name: "", busy: false });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.versions = await this.orm.call("cux.spreadsheet", "get_versions", [
            [this.props.spreadsheetId],
        ]);
        this.state.loading = false;
    }

    formatDate(value) {
        return formatDateTime(deserializeDateTime(value), { showSeconds: false });
    }

    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await this.props.onSave(this.state.name);
            this.state.name = "";
            await this.load();
        } finally {
            this.state.busy = false;
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter") {
            this.save();
        }
    }

    view(version) {
        this.props.close();
        this.props.onView(version);
    }

    restore(version) {
        this.props.close();
        this.props.onRestore(version);
    }
}
