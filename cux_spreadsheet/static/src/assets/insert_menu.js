import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";

// records of a list inserted at most (each one is a row of formulas)
const MAX_LIST_LINES = 500;

// the pivot model reaches the cog menu as env.cuxPivotModel (lazy/pivot_controller_patch.js)

function parseGroupBy(groupBy) {
    const [fieldName, granularity] = groupBy.split(":");
    return granularity ? { fieldName, granularity } : { fieldName };
}

/**
 * What to insert from the list view shown: its visible columns, domain and
 * order, for its records (up to MAX_LIST_LINES).
 */
function listInsertion(env) {
    const root = env.model.root;
    const fields = root.fields;
    const columns = [];
    for (const node of env.config.viewArch.querySelectorAll(":scope > field")) {
        const name = node.getAttribute("name");
        const invisible = node.getAttribute("column_invisible");
        if (!fields[name] || node.getAttribute("optional") === "hide" || ["1", "True", "true"].includes(invisible)) {
            continue;
        }
        if (["one2many", "many2many", "binary", "properties", "json"].includes(fields[name].type)) {
            continue;
        }
        columns.push({ name, string: node.getAttribute("string") || fields[name].string });
    }
    return {
        type: "list",
        linesNumber: Math.min(root.count || 0, MAX_LIST_LINES),
        definition: {
            model: root.resModel,
            domain: env.searchModel.domain,
            context: {},
            orderBy: (root.orderBy || []).map(({ name, asc }) => ({ name, asc })),
            columns,
            name: env.config.getDisplayName?.() || env.config.displayName || root.resModel,
        },
    };
}

/** What to insert from the pivot view shown: its measures and groupings. */
function pivotInsertion(env) {
    const metaData = env.cuxPivotModel.metaData;
    return {
        type: "pivot",
        definition: {
            type: "ODOO",
            model: metaData.resModel,
            domain: env.searchModel.domain,
            context: {},
            measures: metaData.activeMeasures.map((measure) => ({ id: measure, fieldName: measure })),
            rows: metaData.fullRowGroupBys.map(parseGroupBy),
            columns: metaData.fullColGroupBys.map(parseGroupBy),
            name: env.config.getDisplayName?.() || env.config.displayName || metaData.resModel,
        },
    };
}

/** Pick the spreadsheet to insert in, or create a new one. */
export class CuxSpreadsheetPickerDialog extends Component {
    static template = "cux_spreadsheet.SpreadsheetPickerDialog";
    static components = { Dialog };

    props = useProps({
        defaultName: t.string(),
        onPick: t.function(),
        close: t.function(),
    });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ spreadsheets: [], loading: true, name: this.props.defaultName });
        onWillStart(async () => {
            this.state.spreadsheets = await this.orm.searchRead(
                "cux.spreadsheet",
                [],
                ["name", "res_name", "write_date"],
                { order: "write_date desc", limit: 30 }
            );
            this.state.loading = false;
        });
    }

    formatDate(value) {
        return formatDateTime(deserializeDateTime(value), { showSeconds: false });
    }

    pick(spreadsheetId) {
        this.props.close();
        this.props.onPick(spreadsheetId);
    }

    async createAndPick() {
        const spreadsheetId = await this.orm.call("cux.spreadsheet", "action_create_blank", [
            this.state.name.trim() || this.props.defaultName,
        ]);
        this.pick(spreadsheetId);
    }
}

export class CuxInsertInSpreadsheetMenuItem extends Component {
    static template = "cux_spreadsheet.InsertInSpreadsheetMenuItem";
    static components = { DropdownItem };

    setup() {
        this.dialog = useService("dialog");
        this.actionService = useService("action");
    }

    onSelected() {
        const insertion =
            this.env.config.viewType === "pivot" ? pivotInsertion(this.env) : listInsertion(this.env);
        if (insertion.type === "list" && !insertion.definition.columns.length) {
            this.env.services.notification.add(_t("This list has no column to insert."), {
                type: "warning",
            });
            return;
        }
        this.dialog.add(CuxSpreadsheetPickerDialog, {
            defaultName: insertion.definition.name,
            onPick: (spreadsheetId) =>
                this.actionService.doAction({
                    type: "ir.actions.client",
                    tag: "cux_spreadsheet_action",
                    name: insertion.definition.name,
                    params: { spreadsheet_id: spreadsheetId, insert_odoo_data: insertion },
                }),
        });
    }
}

registry.category("cogMenu").add(
    "cux-insert-in-spreadsheet",
    {
        Component: CuxInsertInSpreadsheetMenuItem,
        groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
        isDisplayed: ({ config, searchModel, cuxPivotModel }) =>
            config.actionType === "ir.actions.act_window" &&
            (config.viewType === "list" || (config.viewType === "pivot" && Boolean(cuxPivotModel))) &&
            searchModel.resModel !== "cux.spreadsheet",
    },
    { sequence: 30 }
);
