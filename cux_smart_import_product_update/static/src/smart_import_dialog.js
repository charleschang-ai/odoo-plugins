import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { SmartImportDialog } from "@cux_smart_import/smart_import_dialog";

/**
 * Updates: the mode "Update the existing records only", and no import while
 * a field of the key ("Internal Reference + Name") has no column: every row
 * would be a new record, or an error.
 */
patch(SmartImportDialog.prototype, {
    get missingKeyFields() {
        if (this.isDocument || this.state.mode === "create" || !this.state.keyField) {
            return [];
        }
        return this.state.keyField.split(",").filter((fname) => !this.state.mapping.includes(fname));
    },

    get missingKeyLabel() {
        const missing = this.missingKeyFields;
        if (this.state.step !== "map" || this.state.busy || !missing.length) {
            return "";
        }
        const labels = missing.map((fname) => this.candidatesByName[fname]?.label || fname);
        return _t(
            "Choose the column of %s: the existing records are found with it. Click the title of the column to choose its field.",
            labels.join(" + ")
        );
    },

    get canApply() {
        return super.canApply && !this.missingKeyFields.length;
    },
});
