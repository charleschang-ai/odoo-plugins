import { _t } from "@web/core/l10n/translation";
import { x2ManyCommands } from "@web/core/orm_plugin";
import {
    completeActiveFields,
    getFieldsSpec,
    makeActiveField,
} from "@web/model/relational_model/utils";

const ENGINE = "cux.paste.engine";
const SUPPORTED_TYPES = new Set([
    "char",
    "text",
    "html",
    "integer",
    "float",
    "monetary",
    "boolean",
    "date",
    "datetime",
    "selection",
    "many2one",
    "many2many",
]);
// rows sent per server call: each line replays a few onchanges server side
const LINES_CHUNK = 20;
const RECORDS_CHUNK = 50;

function isAlwaysTrue(expr) {
    return ["1", "True", "true"].includes(String(expr ?? "").trim());
}

function getListSpec(list) {
    return getFieldsSpec(list.activeFields, list.fields, list.evalContext || list.context, {
        withInvisible: true,
    });
}

function chunks(items, size) {
    const result = [];
    for (let i = 0; i < items.length; i += size) {
        result.push(items.slice(i, i + size));
    }
    return result;
}

/**
 * The fields a pasted column can be mapped to: the editable columns of the
 * list, including the optional columns the user did not display (on sales
 * orders, the product fields are optional columns).
 *
 * @param {import("@web/views/list/list_renderer").ListRenderer} renderer
 * @param {string} [excludedField] the field pointing to the parent document
 */
export function getPasteCandidates(renderer, excludedField) {
    const list = renderer.props.list;
    const shown = [];
    const hidden = [];
    const seen = new Set();
    for (const column of renderer.allColumns) {
        const fieldNodes =
            column.type === "field" ? [column] : column.type === "column_group" ? column.fields : [];
        let groupHidden = false;
        try {
            groupHidden = renderer.evalColumnInvisible(column.column_invisible);
        } catch {
            groupHidden = false;
        }
        const groupOptionalHidden =
            column.optional && !renderer.optionalActiveFields[column.name];
        for (const node of fieldNodes) {
            const name = node.name;
            const field = list.fields[name];
            if (!field || seen.has(name) || name === "id" || name === excludedField) {
                continue;
            }
            if (!SUPPORTED_TYPES.has(field.type) || field.readonly || node.isHandle) {
                continue;
            }
            if (isAlwaysTrue(node.readonly) || isAlwaysTrue(node.invisible)) {
                continue;
            }
            let nodeHidden = false;
            if (column.type === "column_group") {
                try {
                    nodeHidden = renderer.evalColumnInvisible(node.column_invisible);
                } catch {
                    nodeHidden = false;
                }
            }
            if (groupHidden || nodeHidden) {
                if (isAlwaysTrue(column.column_invisible) || isAlwaysTrue(node.column_invisible)) {
                    continue; // technical field, never shown
                }
            }
            seen.add(name);
            const optionalHidden =
                groupOptionalHidden ||
                (column.type === "column_group" &&
                    node.optional &&
                    !renderer.optionalActiveFields[name]);
            const candidate = {
                name,
                label: (column.type === "field" ? column.label : node.label) || field.string,
                visible: !(groupHidden || nodeHidden || optionalHidden),
                type: field.type,
                relation: field.relation || false,
            };
            (candidate.visible ? shown : hidden).push(candidate);
        }
    }
    return [...shown, ...hidden];
}

/**
 * Lines of a document being edited (one2many list in a form view): the rows
 * become new lines of the unsaved document, exactly as if they had been added
 * with "Add a line"; nothing is written before the document is saved.
 */
export function makeLinesTarget(renderer) {
    const list = renderer.props.list;
    const parent = list._parent;
    const fieldName = renderer.props.nestedKeyOptionalFieldsData.field;
    const relationField = list.config.relationField;
    const partnerField = parent.fields.partner_id;
    const partner =
        partnerField?.type === "many2one" && partnerField.relation === "res.partner"
            ? parent.data.partner_id
            : false;
    const fieldLabel = parent.fields[fieldName]?.string || "";
    // the kind of invoice tells which taxes pasted rates refer to (sales
    // taxes on a customer invoice, purchase taxes on a vendor bill)
    const context = { ...list.context };
    if (typeof parent.data.move_type === "string") {
        context.default_move_type = parent.data.move_type;
    }
    // the records of the document's company are matched, not those of the
    // company the user works in
    const companyField = parent.fields.company_id;
    if (companyField?.type === "many2one" && parent.data.company_id?.id) {
        context.cux_paste_company_id = parent.data.company_id.id;
    }
    return {
        mode: "lines",
        title: fieldLabel ? _t("Paste from Excel: %s", fieldLabel) : _t("Paste from Excel"),
        model: list.resModel,
        contextKey: `${parent.resModel}.${fieldName}`,
        partnerId: partner?.id || false,
        context,
        candidates: getPasteCandidates(renderer, relationField),
        exclude: [relationField],
        applyLabel: (count) =>
            count === 1 ? _t("Add 1 line") : _t("Add %s lines", count),
        apply: (rows, { onProgress }) =>
            applyLines(renderer, { fieldName, relationField, rows, onProgress }),
    };
}

/**
 * The message of an error raised by a server call, to show it on the rows it
 * concerns.
 */
function errorMessage(error) {
    return String(error?.data?.message || error?.message || error || _t("Unknown error"));
}

/**
 * Build the lines on the server, then add those that could be built to the
 * document in one go.
 *
 * @returns {Promise<{results: {error?: string}[]}>} one result per row: a
 *     row with an error is not added
 */
async function applyLines(renderer, { fieldName, relationField, rows, onProgress }) {
    const list = renderer.props.list;
    const parent = list._parent;
    // an empty line opened by "Add a line" before pasting is dropped
    await list.leaveEditMode();
    const parentValues = parent._getChanges(parent._changes, { withReadonly: true });
    delete parentValues[fieldName];
    if (!parent.isNew) {
        parentValues.id = parent.resId;
    }
    await addListFields(renderer, list, rows);
    const spec = getListSpec(list);
    const lines = [];
    for (const chunk of chunks(rows, LINES_CHUNK)) {
        try {
            const result = await renderer.orm.call(
                ENGINE,
                "build_lines",
                [list.resModel, { relation_field: relationField, values: parentValues }, spec, chunk],
                { context: list.context }
            );
            lines.push(...result.lines);
        } catch (error) {
            // the server refused the whole call: the lines built so far are
            // still added, the others are reported on their rows
            const message = errorMessage(error);
            lines.push(...chunk.map(() => ({ error: message })));
            for (let i = lines.length; i < rows.length; i++) {
                lines.push({ error: message });
            }
            break;
        }
        onProgress(lines.length);
    }
    const added = lines.filter((line) => !line.error);
    const handle = list.handleField;
    if (handle && added.length) {
        let sequence = Math.max(
            0,
            ...list.records.map((record) => record.data[handle] || 0),
            (added[0].values[handle] || 1) - 1
        );
        for (const line of added) {
            line.values[handle] = ++sequence;
        }
    }
    if (added.length) {
        await list.applyCommands(
            added.map((line) => [x2ManyCommands.CREATE, false, line.values])
        );
    }
    notifyDone(renderer, {
        done: added.length,
        doneMessage:
            added.length === 1 ? _t("1 line added.") : _t("%s lines added.", added.length),
        lines,
    });
    return { results: lines.map((line) => (line.error ? { error: line.error } : {})) };
}

/**
 * A column may be pasted into a field the list does not show (a custom field,
 * a field of the line form): the field is added, hidden, to the fields of the
 * list, as the web client does when a line is opened in its form, so that the
 * new lines carry its value and save it with the document.
 */
async function addListFields(renderer, list, rows) {
    const missing = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter(
        (name) => !(name in list.activeFields)
    );
    if (!missing.length) {
        return;
    }
    const fields = await renderer.orm.call(list.resModel, "fields_get", [missing], {
        context: list.context,
    });
    const activeFields = {};
    for (const [name, field] of Object.entries(fields)) {
        const activeField = makeActiveField();
        if (field.type === "many2many") {
            activeField.related = {
                activeFields: { display_name: makeActiveField() },
                fields: { display_name: { name: "display_name", type: "char" } },
            };
        }
        activeFields[name] = activeField;
        field.name = name;
    }
    completeActiveFields(list.activeFields, activeFields);
    Object.assign(list.fields, fields);
}

/**
 * List view of a model allowed in the settings: the rows are created as
 * records right away, with an "Undo" button on the confirmation.
 */
export function makeRecordsTarget(renderer, title) {
    const list = renderer.props.list;
    return {
        mode: "records",
        title: title ? _t("Paste from Excel: %s", title) : _t("Paste from Excel"),
        model: list.resModel,
        contextKey: "list",
        partnerId: false,
        context: list.context,
        candidates: getPasteCandidates(renderer),
        applyLabel: (count) =>
            count === 1 ? _t("Create 1 record") : _t("Create %s records", count),
        apply: (rows, { onProgress }) => applyRecords(renderer, { rows, onProgress }),
    };
}

/**
 * Create the records chunk by chunk: each chunk is committed with the call
 * that creates it.
 *
 * @returns {Promise<{results: {error?: string}[]}>} one result per row
 */
async function applyRecords(renderer, { rows, onProgress }) {
    const list = renderer.props.list;
    const spec = getListSpec(list);
    const ids = [];
    const results = rows.map(() => ({}));
    let offset = 0;
    for (const chunk of chunks(rows, RECORDS_CHUNK)) {
        try {
            const result = await renderer.orm.call(
                ENGINE,
                "create_records",
                [list.resModel, spec, chunk],
                { context: list.context }
            );
            ids.push(...result.ids);
            for (const error of result.errors) {
                results[offset + error.index] = { error: error.message };
            }
        } catch (error) {
            // the records of the previous chunks are created: the rows of
            // this chunk and of the next ones are reported as not created
            const message = errorMessage(error);
            for (let i = offset; i < rows.length; i++) {
                results[i] = { error: message };
            }
            break;
        }
        offset += chunk.length;
        onProgress(offset);
    }
    try {
        await list.model.load();
    } catch (error) {
        // the records are created: reporting an error here would have them
        // created twice by the next "Add"
        console.warn("Paste from Excel: could not reload the list", error);
    }
    notifyDone(renderer, {
        done: ids.length,
        doneMessage:
            ids.length === 1 ? _t("1 record created.") : _t("%s records created.", ids.length),
        lines: [],
        undo: ids.length
            ? async () => {
                  await renderer.orm.unlink(list.resModel, ids);
                  await list.model.load();
              }
            : null,
    });
    return { results };
}

/**
 * Confirm what was added, with the warnings of the onchanges (a product to
 * reorder, a customer on hold, ...). The rows that failed are not listed
 * here: the paste dialog stays open on them.
 */
function notifyDone(renderer, { done, doneMessage, lines, undo }) {
    if (!done) {
        return;
    }
    const warnings = [...new Set(lines.flatMap((line) => line.warnings || []))];
    let message = doneMessage;
    if (warnings.length) {
        message += "\n" + warnings.slice(0, 3).join("\n");
    }
    const close = renderer.notificationService.add(String(message), {
        type: warnings.length ? "warning" : "success",
        sticky: Boolean(warnings.length),
        // leave time to click "Undo"
        autocloseDelay: undo ? 12000 : 4000,
        className: "o_cux_paste_notification",
        buttons: undo
            ? [
                  {
                      name: String(_t("Undo")),
                      onClick: async () => {
                          close();
                          await undo();
                      },
                  },
              ]
            : [],
    });
}
