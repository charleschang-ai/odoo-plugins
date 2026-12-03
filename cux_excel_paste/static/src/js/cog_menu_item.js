import { Component } from "@odoo/owl";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { exprToBoolean } from "@web/core/utils/strings";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";
import { getPastableListModels, pasteHandlers } from "./list_renderer_patch";

/**
 * "Paste from Excel" in the cog menu of the list views whose model is allowed
 * in the settings: opens the paste dialog of the displayed list.
 */
export class PasteFromExcelMenuItem extends Component {
    static template = "cux_excel_paste.PasteFromExcelMenuItem";
    static components = { DropdownItem };

    onSelected() {
        pasteHandlers.get(this.env.config)?.();
    }
}

registry.category("cogMenu").add(
    "cux-paste-from-excel",
    {
        Component: PasteFromExcelMenuItem,
        groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
        isDisplayed: ({ config, searchModel }) => {
            const ui = useService("ui");
            return (
                !ui.isSmall &&
                config.actionType === "ir.actions.act_window" &&
                config.viewType === "list" &&
                getPastableListModels().includes(searchModel.resModel) &&
                exprToBoolean(config.viewArch.getAttribute("create"), true)
            );
        },
    },
    { sequence: 2 }
);
