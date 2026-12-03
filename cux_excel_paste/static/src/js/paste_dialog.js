import { Component, onMounted, proxy, signal, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { SelectMenu } from "@web/core/select_menu/select_menu";
import { useService } from "@web/core/utils/hooks";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { parseClipboardTable } from "./clipboard";
import { PasteBatchDialog, quickSearchFilters } from "./paste_batch_dialog";

export const MAX_PASTE_ROWS = 1000;
// as many as the server reads (MAX_COLUMNS of paste_engine.py)
export const MAX_PASTE_COLUMNS = 60;
const ENGINE = "cux.paste.engine";
const KEY_SEPARATOR = "\u001f";
const IGNORE = "__ignore__";
const NUMERIC_TYPES = ["integer", "float", "monetary"];
// numbers whose sum means nothing
const RATE_FIELDS = /price|discount|rate|percent|sequence/;
const ADDED_STATUSES = ["ok", "warning"];

/**
 * Preview of pasted spreadsheet rows, where each column is mapped to a field.
 *
 * The dialog only prepares the rows: the `target` prop (see
 * paste_targets.js) knows where they go and applies them, so the same dialog
 * serves the lines of a document and the list views.
 *
 * target: {
 *   model, contextKey, partnerId, context,
 *   candidates: [{ name, label, visible, type, relation }],  (the columns of the list)
 *   exclude: [field names never proposed],
 *   applyLabel(count) -> string,
 *   apply(rows, { onProgress }) -> Promise<{ results: [{ error? }] }>,
 * }
 *
 * Every column can be mapped to any writable field of the model (custom
 * fields included): the server returns them with the fields it suggests for
 * each column, and the drop-down of a column can be searched.
 *
 * A cell whose content cannot be used (a number, a date, a record that is not
 * found) makes its row an error: the row is never added with a value silently
 * dropped. The values of a column that cannot be used are handled together:
 * create the records, pick existing ones, leave the cells empty or skip the
 * rows. A row that fails when it is added stays in the dialog with the reason,
 * to be fixed and added again, while the other rows are added.
 */
export class PasteDialog extends Component {
    static template = "cux_excel_paste.PasteDialog";
    static components = { Dialog, SelectMenu };

    props = useProps({
        close: t.function(),
        title: t.string().optional(),
        text: t.string().optional(""),
        target: t.object(),
    });

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.inputRef = signal.ref();
        this.state = proxy({
            step: "input",
            rows: [],
            truncated: false,
            truncatedColumns: false,
            hasHeader: false,
            mapping: [],
            source: [],
            kinds: [],
            fields: [],
            suggestions: [],
            resolved: [],
            required: [],
            creatable: {},
            numbers: [],
            // "col<sep>text" -> {id, display_name}: a record picked by hand
            picks: {},
            // "col<sep>text" -> true: the cells left empty on purpose
            blanked: {},
            // what to do with the records that are not found, like the options
            // of the import: "ask" (row by row), "create" or "skip" (their rows).
            // Nothing is created before the rows are added.
            missingMode: "ask",
            // "col<sep>text" -> true / false: create this value or not, whatever
            // the mode says
            creates: {},
            // row index -> false: the rows left out
            included: {},
            // row index -> true: the rows added already
            applied: {},
            // row index -> message: the rows that could not be added
            failures: {},
            lastResult: null,
            filter: "all",
            busy: false,
            progress: null,
            error: "",
        });
        this.resolveToken = 0;
        this.remembered = false;
        this.viewCache = { key: [], value: null };
        this.numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
        this.state.missingMode = this.readMissingMode();
        if (this.env.dialogData) {
            // Escape or the cross while rows are being added: let them finish
            this.env.dialogData.dismiss = () => this.onDismiss();
        }
        onMounted(() => {
            if (this.props.text) {
                this.load(this.props.text);
            } else {
                this.inputRef()?.focus();
            }
        });
    }

    get target() {
        return this.props.target;
    }

    get title() {
        return this.props.title || _t("Paste from Excel");
    }

    // ------------------------------------------------------------------
    // Fields of the columns
    // ------------------------------------------------------------------

    get fields() {
        return this.state.fields.length ? this.state.fields : this.target.candidates;
    }

    /** Called for every cell: built once per list of fields. */
    get candidatesByName() {
        const fields = this.fields;
        if (this.fieldsCache?.fields !== fields) {
            this.fieldsCache = {
                fields,
                byName: Object.fromEntries(fields.map((field) => [field.name, field])),
            };
        }
        return this.fieldsCache.byName;
    }

    get ignoreLabel() {
        return _t("Ignored");
    }

    get searchPlaceholder() {
        return _t("Search a field...");
    }

    get ignoreChoices() {
        return [{ value: IGNORE, label: _t("Ignore this column") }];
    }

    get labelCounts() {
        const counts = {};
        for (const field of this.fields) {
            counts[field.label] = (counts[field.label] || 0) + 1;
        }
        return counts;
    }

    fieldChoice(field, col, counts) {
        // the technical name tells apart fields with the same label; in
        // debug mode it is always shown, so that it can be searched
        let label = field.label;
        if (odoo.debug || counts[field.label] > 1) {
            label += ` (${field.name})`;
        }
        if (field.custom) {
            label += ` · ${_t("custom")}`;
        }
        const usedBy = this.state.mapping.indexOf(field.name);
        if (usedBy !== -1 && usedBy !== col) {
            label += ` · ${_t("now in column %s", usedBy + 1)}`;
        }
        return { value: field.name, label };
    }

    /**
     * Drop-down of a column: the suggested fields first, then the columns of
     * the list, its hidden columns and every other field.
     */
    columnGroups(col) {
        const byName = this.candidatesByName;
        const counts = this.labelCounts;
        const suggested = (this.state.suggestions[col] || []).filter((name) => name in byName);
        const groups = [];
        if (suggested.length) {
            groups.push({
                label: _t("Suggested"),
                section: "",
                choices: suggested.map((name) => this.fieldChoice(byName[name], col, counts)),
            });
        }
        const titles = {
            list: _t("Columns of the list"),
            hidden: _t("Hidden columns"),
            other: _t("Other fields"),
        };
        for (const group of ["list", "hidden", "other"]) {
            const choices = this.fields
                .filter((field) => (field.group || (field.visible ? "list" : "hidden")) === group)
                .filter((field) => !suggested.includes(field.name))
                .map((field) => this.fieldChoice(field, col, counts));
            if (choices.length) {
                groups.push({ label: titles[group], section: "", choices });
            }
        }
        return groups;
    }

    get columnIndexes() {
        return [...Array(this.state.rows[0]?.length || 0).keys()];
    }

    /** Called for every cell: the rows are only copied when they change. */
    get dataRows() {
        const { rows, hasHeader } = this.state;
        if (this.rowsCache?.rows !== rows || this.rowsCache.hasHeader !== hasHeader) {
            this.rowsCache = { rows, hasHeader, data: hasHeader ? rows.slice(1) : rows };
        }
        return this.rowsCache.data;
    }

    get hasRememberedLayout() {
        return this.state.source.includes("memory");
    }

    columnHint(col) {
        if (this.state.hasHeader) {
            return this.state.rows[0][col];
        }
        if (this.state.source[col] === "content") {
            return _t("guessed from the content");
        }
        return "";
    }

    columnLabel(col) {
        const field = this.candidatesByName[this.state.mapping[col]];
        return field?.label || this.columnHint(col) || _t("Column %s", col + 1);
    }

    columnBadge(col) {
        return this.state.source[col] === "learned" ? _t("learned") : "";
    }

    /** Pictures placed in cells are copied as their number only. */
    columnNote(col) {
        return this.state.kinds[col] === "p"
            ? _t("Pictures in cells: only their number is copied, not the picture itself.")
            : "";
    }

    // ------------------------------------------------------------------
    // Rows and cells
    // ------------------------------------------------------------------

    pickKey(col, text) {
        return `${col}${KEY_SEPARATOR}${(text || "").trim()}`;
    }

    getPick(col, text) {
        return this.state.picks[this.pickKey(col, text)];
    }

    /**
     * The server result for a cell, with what the user decided for its value:
     * a record picked by hand, or the cell left empty.
     */
    getCell(rowIndex, col) {
        const cell = this.state.resolved[rowIndex]?.cells?.[String(col)];
        if (!cell) {
            return null;
        }
        const key = this.pickKey(col, this.dataRows[rowIndex][col]);
        const cand = this.candidatesByName[this.state.mapping[col]];
        if (cand?.type === "many2one" && this.state.picks[key]) {
            const pick = this.state.picks[key];
            return {
                ...cell,
                status: "ok",
                value: pick.id,
                display: pick.display_name,
                message: "",
                picked: true,
            };
        }
        if (this.state.blanked[key]) {
            return {
                ...cell,
                status: "ok",
                value: undefined,
                display: _t("left empty"),
                message: "",
                blanked: true,
            };
        }
        if (this.willCreate(col, key, cell)) {
            return {
                ...cell,
                status: "ok",
                value: undefined,
                display: _t("To create: %s", (this.dataRows[rowIndex][col] || "").trim()),
                message: "",
                toCreate: true,
            };
        }
        return cell;
    }

    /**
     * Whether a value that matches no record is created when the rows are
     * added: the choice made for this value, else the mode chosen for the
     * records not found, which only takes the values nothing looks like (a
     * value that several records may be is left to the user rather than
     * created twice).
     */
    willCreate(col, key, cell) {
        if (cell.value !== null && cell.value !== undefined) {
            return false;
        }
        if (!key.slice(key.indexOf(KEY_SEPARATOR) + 1) || this.creatable(col) !== "quick") {
            return false;
        }
        const choice = this.state.creates[key];
        if (choice !== undefined) {
            return choice;
        }
        return this.state.missingMode === "create" && cell.match === "none";
    }

    /** Whether a row holds a record that is not found and not handled yet. */
    hasMissing(rowIndex) {
        return this.state.mapping.some((fname, col) => {
            if (!fname || !this.isPickable(col)) {
                return false;
            }
            const cell = this.getCell(rowIndex, col);
            return cell && cell.match === "none" && this.isUnread(cell);
        });
    }

    get missingStorageKey() {
        return `cux_excel_paste.missing_mode.${this.target.model}`;
    }

    readMissingMode() {
        try {
            const mode = window.localStorage.getItem(this.missingStorageKey);
            return ["ask", "create", "skip"].includes(mode) ? mode : "ask";
        } catch {
            return "ask";
        }
    }

    /** The mode for the records not found: kept for the next pastes. */
    setMissingMode(mode) {
        this.state.missingMode = mode;
        // the mode decides again for every value
        this.state.creates = {};
        this.state.failures = Object.fromEntries(
            Object.entries(this.state.failures).filter(([rowIndex]) => !this.hasMissing(Number(rowIndex)))
        );
        try {
            window.localStorage.setItem(this.missingStorageKey, mode);
        } catch {
            // private window: the mode is only kept for this paste
        }
    }

    missingModeLabel(mode, view) {
        const { creatable, rows } = view.missing;
        return {
            ask: _t("Handle each row"),
            create: creatable ? _t("Create them (%s)", creatable) : _t("Create them"),
            skip: rows ? _t("Skip the rows (%s)", rows) : _t("Skip the rows"),
        }[mode];
    }

    missingModeTitle(mode, view) {
        return {
            ask: _t("The rows of the records not found are shown as problems: pick, create or skip them one by one."),
            create: _t("The records not found are created when the rows are added (not before): %s. A value that looks like several existing records is left to choose; records that need more than a name (accounts, taxes, units) cannot be created this way.", view.missing.names.join(", ") || "-"),
            skip: _t("The rows of the records not found are left out. Tick a row to handle it: pick or create its record."),
        }[mode];
    }

    isUnread(cell) {
        return (
            cell && !cell.blanked && !cell.toCreate && (cell.value === null || cell.value === undefined)
        );
    }

    isPickable(col) {
        return this.candidatesByName[this.state.mapping[col]]?.type === "many2one";
    }

    /** "quick" (from the pasted name), "form" (from its form only) or false. */
    creatable(col) {
        return this.isPickable(col) ? this.state.creatable[this.state.mapping[col]] || false : false;
    }

    computeRowStatus(rowIndex) {
        if (this.state.applied[rowIndex]) {
            return "done";
        }
        if (this.state.failures[rowIndex]) {
            return "failed";
        }
        const resolved = this.state.resolved[rowIndex];
        if (!resolved) {
            return "pending";
        }
        if (resolved.status === "empty") {
            return "empty";
        }
        if (resolved.status === "total" && this.state.included[rowIndex] !== true) {
            return "total";
        }
        let status = "ok";
        this.state.mapping.forEach((fname, col) => {
            if (!fname) {
                return;
            }
            const required = this.state.required.includes(fname);
            const cell = this.getCell(rowIndex, col);
            if (!cell || cell.blanked) {
                if (required) {
                    status = "error";
                }
            } else if (this.isUnread(cell)) {
                status = "error";
            } else if (cell.status !== "ok" && status === "ok") {
                status = "warning";
            }
        });
        return status;
    }

    isIncluded(rowIndex) {
        if (this.state.applied[rowIndex]) {
            return true;
        }
        const choice = this.state.included[rowIndex];
        if (choice !== undefined) {
            return choice;
        }
        const status = this.state.resolved[rowIndex]?.status;
        if (status === "empty" || status === "total") {
            return false;
        }
        return !(this.state.missingMode === "skip" && this.hasMissing(rowIndex));
    }

    /**
     * Everything the grid shows, computed once per change: the status of each
     * row, the counts, the rows of the current filter, the values that cannot
     * be used in each column and the totals of the numeric columns.
     */
    get view() {
        const { state } = this;
        const key = [
            state.resolved, state.mapping, state.picks, state.blanked, state.included,
            state.applied, state.failures, state.filter, state.rows, state.hasHeader,
            state.numbers, state.required, state.creatable, state.missingMode, state.creates,
        ];
        if (this.viewCache.key.length && key.every((item, i) => item === this.viewCache.key[i])) {
            return this.viewCache.value;
        }
        const rows = this.dataRows;
        const statuses = rows.map((_row, rowIndex) => this.computeRowStatus(rowIndex));
        const included = rows.map((_row, rowIndex) => this.isIncluded(rowIndex));
        const counts = {
            all: rows.length, ready: 0, warnings: 0, problems: 0, failed: 0, skipped: 0, done: 0,
        };
        statuses.forEach((status, rowIndex) => {
            if (status === "done") {
                counts.done++;
            } else if (!included[rowIndex] || status === "empty" || status === "total") {
                counts.skipped++;
            } else if (status === "error" || status === "failed") {
                counts.problems++;
                if (status === "failed") {
                    counts.failed++;
                }
            } else if (ADDED_STATUSES.includes(status)) {
                counts.ready++;
                if (status === "warning") {
                    counts.warnings++;
                }
            }
        });
        const isProblem = (rowIndex) =>
            included[rowIndex] && ["error", "failed"].includes(statuses[rowIndex]);
        const matchers = {
            all: () => true,
            problems: isProblem,
            warnings: (rowIndex) => included[rowIndex] && statuses[rowIndex] === "warning",
        };
        // Once the last row of a filter is fixed, show every row again rather
        // than an empty grid.
        const filter = rows.some((_row, rowIndex) => matchers[state.filter](rowIndex))
            ? state.filter
            : "all";
        const entries = rows
            .map((row, index) => ({ row, index }))
            .filter((entry) => matchers[filter](entry.index));
        const problems = this.computeProblems(rows, statuses, included);
        const { creations, missing } = this.computeCreations(rows, statuses, included);
        const value = {
            filter,
            statuses,
            included,
            counts,
            entries,
            problems,
            creations,
            missing,
            createCount: Object.values(creations).reduce((sum, item) => sum + item.marked.length, 0),
            problemColumns: Object.keys(problems).map(Number),
            totals: this.computeTotals(rows, statuses, included),
            excluded: Object.entries(state.included).some(
                ([rowIndex, choice]) => choice === false && !state.applied[rowIndex]
            ),
        };
        this.viewCache = { key, value };
        return value;
    }

    /**
     * Per column, the distinct values that cannot be used (a name that
     * matches no record, a number that cannot be read), with the number of
     * rows that hold them and the records that may match.
     */
    computeProblems(rows, statuses, included) {
        const problems = {};
        this.state.mapping.forEach((fname, col) => {
            if (!fname) {
                return;
            }
            const byText = new Map();
            rows.forEach((row, rowIndex) => {
                const status = statuses[rowIndex];
                if (!included[rowIndex] || ["done", "total", "empty"].includes(status)) {
                    return;
                }
                const cell = this.getCell(rowIndex, col);
                if (!this.isUnread(cell)) {
                    return;
                }
                const text = (row[col] || "").trim();
                const entry = byText.get(text) || {
                    text,
                    count: 0,
                    candidates: cell.candidates || [],
                    message: cell.message || "",
                    // "none": nothing looks like it; "ambiguous": several may be it
                    match: cell.match || false,
                };
                entry.count++;
                byText.set(text, entry);
            });
            if (byText.size) {
                problems[col] = [...byText.values()];
            }
        });
        return problems;
    }

    /**
     * The records not found, over the rows the user did not leave out (the
     * mode "skip" leaves them out itself): per column, the values that match
     * nothing and the values that will be created when the rows are added;
     * in all, what the control of the records not found shows.
     */
    computeCreations(rows, statuses, included) {
        const creations = {};
        const missingRows = new Set();
        const names = new Set();
        let creatable = 0;
        let values = 0;
        const counted = (rowIndex) =>
            this.state.included[rowIndex] !== false &&
            !["done", "total", "empty"].includes(statuses[rowIndex]);
        this.state.mapping.forEach((fname, col) => {
            if (!fname || !this.isPickable(col)) {
                return;
            }
            const quick = this.creatable(col) === "quick";
            const missing = new Set();
            const marked = new Set();
            rows.forEach((row, rowIndex) => {
                const raw = this.state.resolved[rowIndex]?.cells?.[String(col)];
                const text = (row[col] || "").trim();
                if (!counted(rowIndex) || !raw || !text) {
                    return;
                }
                const cell = this.getCell(rowIndex, col);
                // only what the next "Add" creates: not for a row that has
                // another problem, or that is left out
                if (cell.toCreate && included[rowIndex] && ADDED_STATUSES.includes(statuses[rowIndex])) {
                    marked.add(text);
                }
                if (raw.match === "none" && !cell.picked && !cell.blanked) {
                    missing.add(text);
                    missingRows.add(rowIndex);
                }
            });
            values += missing.size;
            if (quick) {
                creatable += missing.size;
                missing.forEach((text) => names.add(text));
            }
            if (missing.size || marked.size) {
                creations[col] = { missing: [...missing], marked: [...marked] };
            }
        });
        return {
            creations,
            missing: { values, creatable, rows: missingRows.size, names: [...names] },
        };
    }

    /** The control of the records not found is shown for a column of records. */
    get hasRecordColumn() {
        return this.state.mapping.some((fname, col) => fname && this.isPickable(col));
    }

    /**
     * Sum of each numeric column over the rows that are or will be added,
     * compared with the total row of the pasted table when there is one: a
     * difference tells that rows are missing or skipped.
     */
    computeTotals(rows, statuses, included) {
        const { numbers, mapping, resolved } = this.state;
        const totalRow = rows.findIndex((_row, rowIndex) => resolved[rowIndex]?.status === "total");
        const columns = {};
        let show = false;
        const counted = (rowIndex) =>
            statuses[rowIndex] === "done" ||
            (included[rowIndex] && ADDED_STATUSES.includes(statuses[rowIndex]));
        const sumOf = (col) => {
            let sum = 0;
            rows.forEach((_row, rowIndex) => {
                if (counted(rowIndex)) {
                    sum += numbers[rowIndex]?.[col] || 0;
                }
            });
            return sum;
        };
        this.columnIndexes.forEach((col) => {
            const field = this.candidatesByName[mapping[col]];
            const pasted = totalRow === -1 ? null : numbers[totalRow]?.[col] ?? null;
            // a column that has a pasted total, or that goes into a number
            // worth adding up (quantities and amounts, not unit prices or rates)
            const summable =
                NUMERIC_TYPES.includes(field?.type) && !RATE_FIELDS.test(field.name);
            if (pasted === null && !summable) {
                return;
            }
            const sum = sumOf(col);
            const difference = pasted === null ? 0 : Math.round((sum - pasted) * 100) / 100;
            columns[col] = {
                sumLabel: this.numberFormat.format(sum),
                pasted,
                match: difference === 0,
                checkLabel:
                    pasted === null
                        ? ""
                        : difference === 0
                        ? _t("= pasted total")
                        : _t("pasted total %(total)s, difference %(difference)s", {
                              total: this.numberFormat.format(pasted),
                              difference: this.numberFormat.format(difference),
                          }),
            };
            show = true;
        });
        // journal items: debits and credits must balance
        let balance = null;
        const debit = mapping.indexOf("debit");
        const credit = mapping.indexOf("credit");
        if (debit !== -1 && credit !== -1) {
            const difference = Math.round((sumOf(debit) - sumOf(credit)) * 100) / 100;
            balance = {
                ok: difference === 0,
                label:
                    difference === 0
                        ? _t("Debits and credits balance")
                        : _t("Debits and credits differ by %s", this.numberFormat.format(difference)),
            };
        }
        return { show, columns, balance };
    }

    rowClass(entry, view) {
        const status = view.statuses[entry.index];
        if (status !== "done" && !view.included[entry.index]) {
            return "o_cux_paste_row_skipped";
        }
        return `o_cux_paste_row_${status}`;
    }

    rowMessage(rowIndex, view) {
        const status = view.statuses[rowIndex];
        if (status === "done") {
            return _t("Added");
        }
        if (status === "failed") {
            return this.state.failures[rowIndex];
        }
        const resolved = this.state.resolved[rowIndex];
        if (!resolved) {
            return "";
        }
        if (status === "error" && !resolved.message) {
            return _t("This row needs attention: it is not added.");
        }
        return resolved.message || "";
    }

    cellClass(rowIndex, col) {
        if (!this.state.mapping[col]) {
            return "o_cux_paste_cell_ignored";
        }
        const cell = this.getCell(rowIndex, col);
        if (!cell) {
            return "";
        }
        if (cell.picked) {
            return "o_cux_paste_cell_picked";
        }
        if (cell.blanked) {
            return "o_cux_paste_cell_blanked";
        }
        if (cell.toCreate) {
            return "o_cux_paste_cell_create";
        }
        if (this.isUnread(cell)) {
            return "o_cux_paste_cell_error";
        }
        return cell.status === "ok" ? "" : `o_cux_paste_cell_${cell.status}`;
    }

    showDisplay(rowIndex, col, cell) {
        return cell && cell.display && cell.display !== (this.dataRows[rowIndex][col] || "").trim();
    }

    problemLabel(col, view) {
        const count = view.problems[col].length;
        return this.isPickable(col) ? _t("%s not matched", count) : _t("%s not readable", count);
    }

    get sizeLabel() {
        return _t("%(rows)s rows, %(columns)s columns", {
            rows: this.dataRows.length,
            columns: this.columnIndexes.length,
        });
    }

    filterLabel(name, view) {
        return {
            all: _t("All (%s)", view.counts.all),
            problems: _t("Problems (%s)", view.counts.problems),
            warnings: _t("To check (%s)", view.counts.warnings),
        }[name];
    }

    problemsLabel(view) {
        const { problems, failed } = view.counts;
        if (this.state.lastResult && failed) {
            return _t(
                "%(added)s rows added, %(failed)s could not be: the reason is shown under each of them. Fix them and add them again, or skip them.",
                { added: this.state.lastResult.added, failed }
            );
        }
        return problems === 1
            ? _t("1 row has a problem and will not be added: fix it below, or skip it.")
            : _t(
                  "%s rows have a problem and will not be added: fix them below, or skip them.",
                  problems
              );
    }

    summary(view) {
        const { ready, problems, skipped, done } = view.counts;
        return {
            done: done ? _t("%s added", done) : "",
            ready: _t("%s ready", ready),
            creates: view.createCount
                ? _t("%s new records created when adding", view.createCount)
                : "",
            problems: problems ? _t("%s need attention and will not be added", problems) : "",
            skipped: skipped ? _t("%s skipped", skipped) : "",
        };
    }

    get applyLabel() {
        return this.target.applyLabel(this.view.counts.ready);
    }

    get closeLabel() {
        return this.view.counts.done ? _t("Close") : _t("Cancel");
    }

    get canApply() {
        return !this.state.busy && this.view.counts.ready > 0;
    }

    // ------------------------------------------------------------------
    // Server calls
    // ------------------------------------------------------------------

    async load(text) {
        const rows = parseClipboardTable(text);
        if (!rows.length) {
            this.state.error = _t(
                "The clipboard holds no cells. Copy the cells in Excel, then paste them here."
            );
            return;
        }
        this.state.error = "";
        this.state.truncated = rows.length > MAX_PASTE_ROWS + 1;
        // the server reads as many columns: the others would be shown, and
        // even mapped, but never added
        this.state.truncatedColumns = rows[0].length > MAX_PASTE_COLUMNS;
        this.state.rows = rows
            .slice(0, MAX_PASTE_ROWS + 1)
            .map((row) => row.slice(0, MAX_PASTE_COLUMNS));
        this.state.picks = {};
        this.state.blanked = {};
        this.state.creates = {};
        this.state.included = {};
        this.state.applied = {};
        this.state.failures = {};
        this.state.lastResult = null;
        this.state.resolved = [];
        this.state.filter = "all";
        this.state.step = "map";
        this.remembered = false;
        await this.analyze(null);
    }

    async analyze(forceHeader) {
        this.state.busy = "analyze";
        try {
            const result = await this.orm.call(
                ENGINE,
                "analyze",
                [this.target.model, this.state.rows, this.target.candidates],
                {
                    context_key: this.target.contextKey,
                    partner_id: this.target.partnerId || false,
                    force_header: forceHeader,
                    exclude: this.target.exclude || [],
                    context: this.target.context,
                }
            );
            // what was decided for the values of a column no longer holds
            // once the column goes to another field; with or without header,
            // the rows are not the same rows any more
            const changed = result.mapping
                .map((fname, col) => (fname !== this.state.mapping[col] ? `${col}${KEY_SEPARATOR}` : null))
                .filter(Boolean);
            const keep = ([key]) => !changed.some((prefix) => key.startsWith(prefix));
            this.state.picks = Object.fromEntries(Object.entries(this.state.picks).filter(keep));
            this.state.blanked = Object.fromEntries(Object.entries(this.state.blanked).filter(keep));
            this.state.creates = Object.fromEntries(Object.entries(this.state.creates).filter(keep));
            this.state.failures = {};
            this.state.lastResult = null;
            this.state.hasHeader = result.has_header;
            this.state.mapping = result.mapping;
            this.state.source = result.source;
            this.state.kinds = result.kinds;
            this.state.fields = result.fields;
            this.state.suggestions = result.suggestions;
            this.state.included = {};
        } finally {
            this.state.busy = false;
        }
        await this.resolve();
    }

    async resolve() {
        const token = ++this.resolveToken;
        this.state.busy = "resolve";
        try {
            const result = await this.orm.call(
                ENGINE,
                "resolve",
                [this.target.model, this.dataRows, this.state.mapping],
                { partner_id: this.target.partnerId || false, context: this.target.context }
            );
            if (token !== this.resolveToken) {
                return;
            }
            this.state.resolved = result.rows;
            this.state.required = result.required;
            this.state.creatable = result.creatable;
            this.state.numbers = result.numbers;
        } catch (error) {
            if (token === this.resolveToken) {
                // the cells read with the previous fields must not be added
                // under the new ones
                this.state.resolved = [];
            }
            throw error;
        } finally {
            if (token === this.resolveToken) {
                this.state.busy = false;
            }
        }
    }

    async remember() {
        // a record created from the pasted name is found by its name next time
        const picks = Object.entries(this.state.picks)
            .filter(([, record]) => !record.created)
            .map(([key, record]) => {
                const [col, text] = key.split(KEY_SEPARATOR);
                return { field: this.state.mapping[Number(col)], text, res_id: record.id };
            });
        try {
            await this.orm.call(
                ENGINE,
                "remember",
                [
                    this.target.model,
                    this.target.contextKey,
                    this.target.partnerId || false,
                    this.state.hasHeader,
                    this.state.hasHeader ? this.state.rows[0] : [],
                    this.state.kinds,
                    this.state.mapping,
                    picks.filter((pick) => pick.field),
                ],
                { sources: this.state.source, context: this.target.context }
            );
        } catch (error) {
            // the layout memory is a convenience: never block the paste on it
            console.warn("Paste from Excel: could not remember the layout", error);
        }
    }

    /**
     * Create the records chosen to be created, for the rows about to be
     * added: they become the values of their cells. A row whose record
     * cannot be created fails with the reason, and is not added.
     */
    async createPending(rowIndexes) {
        const byCol = new Map();
        for (const rowIndex of rowIndexes) {
            this.state.mapping.forEach((fname, col) => {
                if (fname && this.getCell(rowIndex, col)?.toCreate) {
                    const texts = byCol.get(col) || new Set();
                    texts.add((this.dataRows[rowIndex][col] || "").trim());
                    byCol.set(col, texts);
                }
            });
        }
        const picks = { ...this.state.picks };
        const failures = { ...this.state.failures };
        let created = 0;
        for (const [col, texts] of byCol) {
            const result = await this.orm.call(
                ENGINE,
                "create_missing",
                [this.target.model, this.state.mapping[col], [...texts]],
                { context: this.target.context }
            );
            for (const [text, [id, displayName]] of Object.entries(result.created)) {
                picks[this.pickKey(col, text)] = { id, display_name: displayName, created: true };
            }
            created += result.new.length;
            const label = this.columnLabel(col);
            for (const [text, message] of Object.entries(result.errors)) {
                for (const rowIndex of rowIndexes) {
                    if ((this.dataRows[rowIndex][col] || "").trim() === text) {
                        failures[rowIndex] = `${label} “${text}”: ${message}`;
                    }
                }
            }
        }
        this.state.picks = picks;
        this.state.failures = failures;
        if (created) {
            this.notification.add(
                created === 1 ? _t("1 record created.") : _t("%s records created.", created),
                { type: "success" }
            );
        }
    }

    // ------------------------------------------------------------------
    // Handlers
    // ------------------------------------------------------------------

    onPasteInput(ev) {
        const text = ev.clipboardData?.getData("text/plain");
        if (text) {
            ev.preventDefault();
            this.load(text);
        }
    }

    onPasteAgain() {
        this.state.step = "input";
        this.state.rows = [];
        this.state.resolved = [];
        this.state.error = "";
    }

    onToggleHeader(ev) {
        if (this.hasApplied) {
            // rows are added already: they must keep their place
            ev.target.checked = this.state.hasHeader;
            return;
        }
        this.analyze(ev.target.checked);
    }

    get hasApplied() {
        return Object.keys(this.state.applied).length > 0;
    }

    onMappingChange(col, value) {
        const fname = value && value !== IGNORE ? value : false;
        if (fname === (this.state.mapping[col] || false)) {
            return;
        }
        const mapping = this.state.mapping.map((current, index) =>
            fname && index !== col && current === fname ? false : current
        );
        mapping[col] = fname;
        const source = [...this.state.source];
        source[col] = "user";
        const prefix = `${col}${KEY_SEPARATOR}`;
        const keep = ([key]) => !key.startsWith(prefix);
        this.state.picks = Object.fromEntries(Object.entries(this.state.picks).filter(keep));
        this.state.blanked = Object.fromEntries(Object.entries(this.state.blanked).filter(keep));
        this.state.creates = Object.fromEntries(Object.entries(this.state.creates).filter(keep));
        this.state.failures = {};
        this.state.mapping = mapping;
        this.state.source = source;
        this.resolve();
    }

    setFilter(name) {
        this.state.filter = name;
    }

    toggleRow(rowIndex) {
        this.state.included = { ...this.state.included, [rowIndex]: !this.isIncluded(rowIndex) };
    }

    /** Leave out every row that still has a problem, or that failed. */
    skipProblemRows() {
        const view = this.view;
        const included = { ...this.state.included };
        view.statuses.forEach((status, rowIndex) => {
            if (view.included[rowIndex] && ["error", "failed"].includes(status)) {
                included[rowIndex] = false;
            }
        });
        this.state.included = included;
        this.state.filter = "all";
    }

    restoreRows() {
        this.state.included = {};
    }

    /**
     * The rows that failed are checked again (a record deleted in the
     * meantime shows up as not found) and added with the next "Add".
     */
    async retryFailed() {
        this.state.failures = {};
        this.state.lastResult = null;
        await this.resolve();
    }

    /** A row that failed gets another chance once one of its values changes. */
    clearFailures(col, texts) {
        const changed = new Set(texts.map((text) => (text || "").trim()));
        const failures = { ...this.state.failures };
        this.dataRows.forEach((row, rowIndex) => {
            if (failures[rowIndex] && changed.has((row[col] || "").trim())) {
                delete failures[rowIndex];
            }
        });
        this.state.failures = failures;
    }

    onPick(rowIndex, col, ev) {
        const value = ev.target.value;
        ev.target.value = "";
        if (!value) {
            return;
        }
        const text = (this.dataRows[rowIndex][col] || "").trim();
        if (value === "__search") {
            this.searchMore(rowIndex, col);
        } else if (value === "__create") {
            this.markCreate(col, [text]);
        } else if (value === "__create_edit") {
            this.createAndEdit(rowIndex, col);
        } else if (value === "__blank") {
            this.state.blanked = { ...this.state.blanked, [this.pickKey(col, text)]: true };
            this.clearFailures(col, [text]);
        } else if (value === "__batch") {
            this.openBatch(col);
        } else {
            const cell = this.state.resolved[rowIndex].cells[String(col)];
            const candidate = cell.candidates.find(([id]) => String(id) === value);
            if (candidate) {
                this.setPick(col, text, { id: candidate[0], display_name: candidate[1] });
            }
        }
    }

    canLeaveEmpty(col) {
        return !this.state.required.includes(this.state.mapping[col]);
    }

    /**
     * Search the record of a cell, whether it was found or not: the search
     * starts from the pasted text, and a new record can be created from there.
     */
    async searchMore(rowIndex, col) {
        const cand = this.candidatesByName[this.state.mapping[col]];
        const text = (this.dataRows[rowIndex][col] || "").trim();
        const creatable = this.creatable(col);
        const context = this.target.context || {};
        this.dialog.add(SelectCreateDialog, {
            resModel: cand.relation,
            title: _t("Select: %s", cand.label),
            multiSelect: false,
            noCreate: !creatable,
            onCreateEdit: creatable ? () => this.createAndEdit(rowIndex, col) : undefined,
            context,
            dynamicFilters: await quickSearchFilters(this.orm, cand.relation, text, context),
            onSelected: async ([resId]) => {
                if (resId) {
                    await this.pickRecord(col, text, cand.relation, resId);
                }
            },
        });
    }

    /** Open the form of a new record, pre-filled with the pasted name. */
    createAndEdit(rowIndex, col) {
        const cand = this.candidatesByName[this.state.mapping[col]];
        const text = (this.dataRows[rowIndex][col] || "").trim();
        this.dialog.add(FormViewDialog, {
            resModel: cand.relation,
            title: _t("Create: %s", cand.label),
            context: { default_name: text },
            onRecordSaved: async (record) => {
                await this.pickRecord(col, text, cand.relation, record.resId);
            },
        });
    }

    async pickRecord(col, text, resModel, resId) {
        const [record] = await this.orm.webRead(resModel, [resId], {
            specification: { display_name: {} },
        });
        this.setPick(col, text, { id: record.id, display_name: record.display_name });
    }

    /**
     * Decide at once for all the values of a column that cannot be used:
     * create, pick, leave empty or skip.
     */
    openBatch(col) {
        const entries = this.view.problems[col] || [];
        const field = this.candidatesByName[this.state.mapping[col]];
        if (!entries.length || !field) {
            return;
        }
        this.dialog.add(PasteBatchDialog, {
            label: field.label,
            relation: field.type === "many2one" ? field.relation : false,
            creatable: this.creatable(col),
            canLeaveEmpty: this.canLeaveEmpty(col),
            context: this.target.context || {},
            entries,
            onApply: (decisions) => this.applyBatch(col, decisions),
        });
    }

    /** Create these values of a column when the rows are added. */
    markCreate(col, texts) {
        if (!texts.length) {
            return;
        }
        const creates = { ...this.state.creates };
        for (const text of texts) {
            creates[this.pickKey(col, text)] = true;
        }
        this.state.creates = creates;
        this.clearFailures(col, texts);
    }

    /** Do not create this value after all: it is to be handled again. */
    cancelCreate(col, text) {
        this.state.creates = { ...this.state.creates, [this.pickKey(col, text)]: false };
    }

    /** One click: add the rows without the values of a column that cannot be used. */
    blankAll(col) {
        const blanked = { ...this.state.blanked };
        for (const entry of this.view.problems[col] || []) {
            blanked[this.pickKey(col, entry.text)] = true;
        }
        this.state.blanked = blanked;
    }

    /** One click: leave out the rows whose value in a column cannot be used. */
    skipAll(col) {
        const texts = new Set((this.view.problems[col] || []).map((entry) => entry.text));
        const included = { ...this.state.included };
        this.dataRows.forEach((row, rowIndex) => {
            if (!this.state.applied[rowIndex] && texts.has((row[col] || "").trim())) {
                included[rowIndex] = false;
            }
        });
        this.state.included = included;
    }

    async applyBatch(col, { create, pick, blank, skip }) {
        const picks = { ...this.state.picks };
        for (const [text, record] of Object.entries(pick)) {
            picks[this.pickKey(col, text)] = record;
        }
        const blanked = { ...this.state.blanked };
        for (const text of blank) {
            blanked[this.pickKey(col, text)] = true;
        }
        const skipped = new Set(skip.map((text) => text.trim()));
        const included = { ...this.state.included };
        this.dataRows.forEach((row, rowIndex) => {
            if (!this.state.applied[rowIndex] && skipped.has((row[col] || "").trim())) {
                included[rowIndex] = false;
            }
        });
        this.state.picks = picks;
        this.state.blanked = blanked;
        this.state.included = included;
        this.clearFailures(col, [...Object.keys(pick), ...blank]);
        this.markCreate(col, create);
    }

    setPick(col, text, record) {
        this.state.picks = { ...this.state.picks, [this.pickKey(col, text)]: record };
        this.clearFailures(col, [text]);
    }

    clearPick(col, text) {
        const key = this.pickKey(col, text);
        const keep = ([k]) => k !== key;
        this.state.picks = Object.fromEntries(Object.entries(this.state.picks).filter(keep));
        this.state.blanked = Object.fromEntries(Object.entries(this.state.blanked).filter(keep));
    }

    /** Remind of the rows that have a problem before adding the others. */
    onApply() {
        if (!this.canApply) {
            return;
        }
        const { problems, ready } = this.view.counts;
        if (!problems) {
            return this.apply();
        }
        this.dialog.add(ConfirmationDialog, {
            title: _t("Rows with a problem"),
            size: "md",
            body:
                (problems === 1
                    ? _t("1 row still has a problem and will not be added.")
                    : _t("%s rows still have a problem and will not be added.", problems)) +
                "\n" +
                (ready === 1
                    ? _t("Add the other row anyway?")
                    : _t("Add the %s other rows anyway?", ready)),
            confirmLabel: _t("Skip them and add"),
            confirm: () => this.apply(),
            cancelLabel: _t("Go back and fix"),
            cancel: () => this.setFilter("problems"),
        });
    }

    rowsToAdd(view) {
        return this.dataRows
            .map((_row, rowIndex) => rowIndex)
            .filter(
                (rowIndex) =>
                    view.included[rowIndex] && ADDED_STATUSES.includes(view.statuses[rowIndex])
            );
    }

    /**
     * Add the rows that are ready, after creating the records chosen to be
     * created. The rows that fail stay in the dialog with the reason; the
     * dialog closes once nothing failed.
     */
    async apply() {
        this.applying = this.applyRows();
        try {
            await this.applying;
        } finally {
            this.applying = null;
        }
    }

    /**
     * The dialog is closed by Escape or its cross: rows being added are added
     * first, and the rows that could not be added are not lost silently.
     */
    async onDismiss() {
        if (this.applying) {
            await this.applying.catch(() => {});
        }
        const failed = Object.keys(this.state.failures).filter((rowIndex) => !this.state.applied[rowIndex]);
        if (failed.length && this.hasApplied) {
            this.notification.add(
                _t("%s rows were not added: paste them again to fix them.", failed.length),
                { type: "warning", sticky: true }
            );
        }
    }

    async applyRows() {
        if (this.view.createCount) {
            this.state.busy = "apply";
            try {
                await this.createPending(this.rowsToAdd(this.view));
            } finally {
                this.state.busy = false;
            }
        }
        const view = this.view;
        const rows = [];
        const rowIndexes = [];
        this.dataRows.forEach((_row, rowIndex) => {
            if (!view.included[rowIndex] || !ADDED_STATUSES.includes(view.statuses[rowIndex])) {
                return;
            }
            const values = {};
            this.state.mapping.forEach((fname, col) => {
                const cell = fname && this.getCell(rowIndex, col);
                if (cell && !cell.blanked && !this.isUnread(cell)) {
                    values[fname] = cell.value;
                }
            });
            rows.push(values);
            rowIndexes.push(rowIndex);
        });
        let results = [];
        if (rows.length) {
            this.state.busy = "apply";
            this.state.progress = { done: 0, total: rows.length };
            try {
                ({ results } = await this.target.apply(rows, {
                    onProgress: (done) => {
                        this.state.progress = { done, total: rows.length };
                    },
                }));
            } catch (error) {
                this.state.busy = false;
                this.state.progress = null;
                throw error;
            }
        }
        const applied = { ...this.state.applied };
        const failures = { ...this.state.failures };
        let added = 0;
        rowIndexes.forEach((rowIndex, i) => {
            const error = results?.[i]?.error;
            if (error) {
                failures[rowIndex] = error;
            } else {
                applied[rowIndex] = true;
                added++;
            }
        });
        this.state.applied = applied;
        this.state.failures = failures;
        if (added && !this.remembered) {
            this.remembered = true;
            await this.remember();
        }
        this.state.busy = false;
        this.state.progress = null;
        // the rows that failed now, while creating their record or adding
        // them, or before and not added since: the dialog stays open for them
        const failed = Object.keys(failures).filter((rowIndex) => !applied[rowIndex]).length;
        if (!failed) {
            this.props.close();
            return;
        }
        this.state.lastResult = { added, failed };
        this.state.filter = "problems";
    }
}
