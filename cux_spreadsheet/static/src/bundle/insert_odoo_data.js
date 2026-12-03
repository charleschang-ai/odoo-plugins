import { _t } from "@web/core/l10n/translation";
import { uuid } from "@web/core/utils/strings";

/**
 * Insert data of an Odoo list or pivot view in a new sheet of the spreadsheet.
 * The cells hold ODOO.LIST / PIVOT formulas: their values follow the Odoo
 * records (they are fetched again when the spreadsheet is opened).
 *
 * @param {Object} env
 * @param {import("@odoo/o-spreadsheet").Model} model
 * @param {Object} insertion built by the "Insert in an online spreadsheet" menu
 * @param {"list"|"pivot"} insertion.type
 * @param {Object} insertion.definition list or pivot definition (spreadsheet format)
 * @param {number} [insertion.linesNumber] number of records of a list
 */
export async function insertOdooData(env, model, insertion) {
    const getters = model.getters;
    const baseName = (insertion.definition.name || _t("Odoo data")).slice(0, 25);
    let name = baseName;
    for (let index = 2; getters.getSheetIdByName(name); index++) {
        name = `${baseName} (${index})`;
    }
    const sheetId = uuid();
    const activeSheetId = getters.getActiveSheetId();
    let result = model.dispatch("CREATE_SHEET", { sheetId, name, position: getters.getSheetIds().length });
    if (!result.isSuccessful) {
        return notifyFailure(env);
    }
    model.dispatch("ACTIVATE_SHEET", { sheetIdFrom: activeSheetId, sheetIdTo: sheetId });
    if (insertion.type === "list") {
        result = model.dispatch("INSERT_ODOO_LIST", {
            sheetId,
            col: 0,
            row: 0,
            listId: getters.getNextListId(),
            definition: insertion.definition,
            linesNumber: Math.max(1, insertion.linesNumber || 1),
            mode: "static",
        });
    } else {
        const pivotId = uuid().slice(0, 8);
        result = model.dispatch("ADD_PIVOT", { pivotId, pivot: insertion.definition });
        if (result.isSuccessful) {
            const pivot = getters.getPivot(pivotId);
            await pivot.load();
            const table = pivot.getCollapsedTableStructure().export();
            result = model.dispatch("INSERT_PIVOT_WITH_TABLE", {
                sheetId,
                col: 0,
                row: 0,
                pivotId,
                table,
                pivotMode: "dynamic",
            });
            model.dispatch("REFRESH_PIVOT", { id: pivotId });
        }
    }
    if (!result.isSuccessful) {
        return notifyFailure(env);
    }
    env.services.notification.add(
        _t("The data was inserted in the sheet %(sheet)s.", { sheet: name }),
        { type: "success" }
    );
}

function notifyFailure(env) {
    env.services.notification.add(_t("The data could not be inserted in the spreadsheet."), {
        type: "danger",
    });
}
