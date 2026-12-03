import { FileInput } from "@web/core/file_input/file_input";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

/**
 * "Import Excel" next to "New" in the views of the online spreadsheets: the
 * uploaded file becomes a spreadsheet, opened at once.
 */
function useXlsxImport(controller) {
    const action = useService("action");
    const notification = useService("notification");
    controller.onCuxXlsxUploaded = async (result) => {
        if (result?.spreadsheet_id) {
            await action.doAction({
                type: "ir.actions.client",
                tag: "cux_spreadsheet_action",
                params: { spreadsheet_id: result.spreadsheet_id },
            });
            return;
        }
        notification.add(result?.message || _t("The file could not be imported."), { type: "danger" });
    };
}

export class CuxSpreadsheetKanbanController extends KanbanController {
    static components = { ...KanbanController.components, FileInput };

    setup() {
        super.setup();
        useXlsxImport(this);
    }
}

export class CuxSpreadsheetListController extends ListController {
    static components = { ...ListController.components, FileInput };

    setup() {
        super.setup();
        useXlsxImport(this);
    }
}

registry.category("views").add("cux_spreadsheet_kanban", {
    ...kanbanView,
    Controller: CuxSpreadsheetKanbanController,
    buttonTemplate: "cux_spreadsheet.KanbanView.Buttons",
});

registry.category("views").add("cux_spreadsheet_list", {
    ...listView,
    Controller: CuxSpreadsheetListController,
    buttonTemplate: "cux_spreadsheet.ListView.Buttons",
});
