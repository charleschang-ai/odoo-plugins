import { Component } from "@odoo/owl";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { exprToBoolean } from "@web/core/utils/strings";
import { session } from "@web/session";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";
import { SmartImportDialog } from "./smart_import_dialog";

export function getSmartImportModels() {
    return session.cux_smart_import_models || [];
}

/**
 * "Smart Import" in the gear menu of the list and kanban views whose model has
 * a Smart Import plugin (see cux.smart.import.engine._cux_handlers).
 */
export class SmartImportMenuItem extends Component {
    static template = "cux_smart_import.SmartImportMenuItem";
    static components = { DropdownItem };

    setup() {
        this.dialog = useService("dialog");
    }

    onSelected() {
        const searchModel = this.env.searchModel;
        this.dialog.add(SmartImportDialog, {
            resModel: searchModel.resModel,
            context: searchModel.globalContext || {},
            onDone: () => searchModel.search(),
        });
    }
}

registry.category("cogMenu").add(
    "cux-smart-import",
    {
        Component: SmartImportMenuItem,
        groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
        isDisplayed: ({ config, searchModel }) => {
            const ui = useService("ui");
            return (
                !ui.isSmall &&
                config.actionType === "ir.actions.act_window" &&
                ["list", "kanban"].includes(config.viewType) &&
                getSmartImportModels().includes(searchModel.resModel) &&
                exprToBoolean(config.viewArch?.getAttribute("create"), true)
            );
        },
    },
    { sequence: 3 }
);
