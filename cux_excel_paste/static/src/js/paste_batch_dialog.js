import { Component, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";

/**
 * The search of a record starts from the pasted text, unless nothing contains
 * it: then every record is listed rather than an empty list.
 */
export async function quickSearchFilters(orm, resModel, text, context = {}) {
    if (!text) {
        return [];
    }
    const domain = [["display_name", "ilike", text]];
    const count = await orm.searchCount(resModel, domain, { context });
    return count ? [{ description: _t("Quick search: %s", text), domain }] : [];
}

/**
 * Decide at once what to do with every value of a column that could not be
 * used: a name that matches no record (or several), a number or a date that
 * cannot be read.
 *
 * For each distinct value: create the record from the name, create it from
 * its form, pick an existing record, leave the cell empty (the row is added
 * without this value) or skip the rows that hold it.
 *
 * entries: [{ text, count, candidates: [[id, name]], message }]
 * onApply({ create: [text], pick: {text: {id, display_name}}, blank: [text], skip: [text] })
 */
export class PasteBatchDialog extends Component {
    static template = "cux_excel_paste.PasteBatchDialog";
    static components = { Dialog };

    props = useProps({
        close: t.function(),
        label: t.string(),
        relation: t.or([t.string(), t.boolean()]).optional(false),
        creatable: t.or([t.string(), t.boolean()]).optional(false),
        canLeaveEmpty: t.boolean().optional(false),
        context: t.object().optional({}),
        entries: t.array(),
        onApply: t.function(),
    });

    setup() {
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        this.state = proxy({
            // text -> { action, record }
            decisions: Object.fromEntries(
                this.props.entries.map((entry) => [entry.text, { action: "", record: null }])
            ),
            busy: false,
        });
    }

    get title() {
        return _t("Unmatched values: %s", this.props.label);
    }

    get intro() {
        const rows = this.props.entries.reduce((sum, entry) => sum + entry.count, 0);
        return _t("%(values)s values could not be used, in %(rows)s rows. Choose what to do with each of them, or with all of them at once.", {
            values: this.props.entries.length,
            rows,
        });
    }

    get canPick() {
        return Boolean(this.props.relation);
    }

    /** The actions offered for every value, in the order of the drop-down. */
    get actions() {
        const actions = [];
        if (this.props.creatable === "quick") {
            actions.push({ value: "create", label: _t("Create it") });
        }
        if (this.props.creatable) {
            actions.push({ value: "create_edit", label: _t("Create and edit...") });
        }
        if (this.canPick) {
            actions.push({ value: "pick", label: _t("Pick an existing record...") });
        }
        if (this.props.canLeaveEmpty) {
            actions.push({ value: "blank", label: _t("Leave the cell empty") });
        }
        actions.push({ value: "skip", label: _t("Skip these rows") });
        return actions;
    }

    /** Buttons that give one action to every value still undecided. */
    get bulkActions() {
        return this.actions.filter((action) => ["create", "blank", "skip"].includes(action.value));
    }

    decision(entry) {
        return this.state.decisions[entry.text];
    }

    get decidedCount() {
        return Object.values(this.state.decisions).filter((decision) => decision.action).length;
    }

    get summary() {
        const counts = { create: 0, pick: 0, blank: 0, skip: 0 };
        for (const entry of this.props.entries) {
            const { action } = this.decision(entry);
            if (action === "create" || action === "create_edit") {
                counts.create++;
            } else if (action in counts) {
                counts[action]++;
            }
        }
        return _t("%(create)s to create, %(pick)s picked, %(blank)s left empty, %(skip)s skipped, %(left)s undecided", {
            ...counts,
            left: this.props.entries.length - this.decidedCount,
        });
    }

    setAll(action, { onlyUndecided = false } = {}) {
        const decisions = { ...this.state.decisions };
        for (const entry of this.props.entries) {
            if (onlyUndecided && decisions[entry.text].action) {
                continue;
            }
            decisions[entry.text] = { action, record: null };
        }
        this.state.decisions = decisions;
    }

    setDecision(entry, decision) {
        this.state.decisions = { ...this.state.decisions, [entry.text]: decision };
    }

    onActionChange(entry, ev) {
        const value = ev.target.value;
        if (value.startsWith("candidate:")) {
            const [id, name] = entry.candidates.find(([id]) => `candidate:${id}` === value);
            this.setDecision(entry, { action: "pick", record: { id, display_name: name } });
        } else if (value === "pick" || value === "create_edit") {
            // the choice is only made once a record is picked or saved: until
            // then the drop-down keeps showing the current decision
            ev.target.value = this.selectValue(entry);
            if (value === "pick") {
                this.searchRecord(entry);
            } else {
                this.createAndEdit(entry);
            }
        } else {
            this.setDecision(entry, { action: value, record: null });
        }
    }

    selectValue(entry) {
        const decision = this.decision(entry);
        if (decision.action === "pick" && decision.record) {
            return `candidate:${decision.record.id}`;
        }
        return decision.action === "pick" ? "" : decision.action;
    }

    pickedLabel(entry) {
        const decision = this.decision(entry);
        return decision.action === "pick" && decision.record ? decision.record.display_name : "";
    }

    async searchRecord(entry) {
        this.dialog.add(SelectCreateDialog, {
            resModel: this.props.relation,
            title: _t("Select: %s", this.props.label),
            multiSelect: false,
            noCreate: true,
            context: this.props.context,
            dynamicFilters: await quickSearchFilters(
                this.orm, this.props.relation, entry.text, this.props.context
            ),
            onSelected: async ([resId]) => {
                if (resId) {
                    this.setDecision(entry, { action: "pick", record: await this.read(resId) });
                }
            },
        });
    }

    createAndEdit(entry) {
        this.dialog.add(FormViewDialog, {
            resModel: this.props.relation,
            title: _t("Create: %s", this.props.label),
            context: { default_name: entry.text },
            onRecordSaved: async (record) => {
                this.setDecision(entry, { action: "pick", record: await this.read(record.resId) });
            },
        });
    }

    async read(resId) {
        const [record] = await this.orm.webRead(this.props.relation, [resId], {
            specification: { display_name: {} },
        });
        return { id: record.id, display_name: record.display_name };
    }

    async onApply() {
        const result = { create: [], pick: {}, blank: [], skip: [] };
        for (const entry of this.props.entries) {
            const { action, record } = this.decision(entry);
            if (action === "create") {
                result.create.push(entry.text);
            } else if (action === "pick" && record) {
                result.pick[entry.text] = record;
            } else if (action === "blank") {
                result.blank.push(entry.text);
            } else if (action === "skip") {
                result.skip.push(entry.text);
            }
        }
        this.state.busy = true;
        try {
            await this.props.onApply(result);
        } finally {
            this.state.busy = false;
        }
        this.props.close();
    }
}
