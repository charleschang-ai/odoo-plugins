import { Component, proxy, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { SelectMenu } from "@web/core/select_menu/select_menu";
import { RecordSelector } from "@web/core/record_selectors/record_selector";
import { getDataURLFromFile } from "@web/core/utils/urls";
import { useService } from "@web/core/utils/hooks";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";

const ENGINE = "cux.smart.import.engine";
const PASTE_ENGINE = "cux.paste.engine";
const KEY_SEPARATOR = "\u001f";
const PREVIEW_ROWS = 200;
const RESOLVE_CHUNK = 500;
const IMPORT_CHUNK = 100;
const MAX_LISTED_ERRORS = 20;
const IGNORE = "__ignore__";
const NUMBER_TYPES = ["float", "integer", "monetary"];
// fields of a line giving its amount: quantity x unit price, less the discount
const QTY_FIELDS = ["product_uom_qty", "product_qty", "quantity"];
const EXTRA_PICTURES = "__extra__";
// rows of the sheet shown in "View the original"
const ORIGINAL_ROWS = 1000;
const ORIGINAL_STORAGE_KEY = "cux_smart_import.show_original";
// details of a new partner read in the file, in the order of the dialog
const PARTNER_DETAILS = ["street", "street2", "zip", "city", "country_id", "phone", "email", "vat"];

function storedShowOriginal() {
    try {
        return window.localStorage.getItem(ORIGINAL_STORAGE_KEY) === "1";
    } catch {
        return false;
    }
}

function storeShowOriginal(show) {
    try {
        window.localStorage.setItem(ORIGINAL_STORAGE_KEY, show ? "1" : "0");
    } catch {
        // a convenience only
    }
}

function columnLetter(col) {
    let letter = "";
    for (let n = col + 1; n > 0; n = Math.floor((n - 1) / 26)) {
        letter = String.fromCharCode(65 + ((n - 1) % 26)) + letter;
    }
    return letter;
}

function chunks(items, size) {
    const result = [];
    for (let i = 0; i < items.length; i += size) {
        result.push(items.slice(i, i + size));
    }
    return result;
}

function emptyDocument() {
    return {
        // "existing": a partner of the database; "new": created with the document
        partnerMode: "existing",
        partnerId: false,
        partnerName: "",
        partnerText: "",
        partnerMatch: "none",
        partnerCandidates: [],
        partnerPicked: false,
        // address, phone, e-mail and tax ID read with the partner in the file
        partnerDetails: {},
        // the partner to create: {name, street, zip, country_id, phone, email, vat...}
        newPartner: { name: "" },
        open: true,
        values: {},
        // key fields of the document (date, validity, payment terms...):
        // [{role, name, label, type, relation, text, value, display, extra}]
        fields: [],
        // other fields of the document found in the file: [{name, label, value, display, included}]
        extra: [],
        // what else the file says, kept in the chatter: [{label, value, included}]
        infos: [],
        // notes typed in the dialog
        note: "",
        total: false,
    };
}

/**
 * Import a file (Excel, CSV, Word, PDF) into the records of a model, or into
 * one document (a sales or purchase order and its lines).
 *
 * Steps: "upload" (choose the file and how to import), "map" (check the
 * field of each column and the rows; for a document, its partner and
 * references too), "done" (result, with "Undo").
 * The cell conversion is the one of "Paste from Excel" (cux.paste.engine);
 * the file, the column matching, the pictures and the records are handled by
 * cux.smart.import.engine.
 */
export class SmartImportDialog extends Component {
    static template = "cux_smart_import.SmartImportDialog";
    static components = { Dialog, SelectMenu, RecordSelector };

    props = useProps({
        close: t.function(),
        resModel: t.string(),
        context: t.object().optional(),
        onDone: t.function().optional(),
    });

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = proxy({
            step: "upload",
            target: null,
            filename: "",
            kind: "spreadsheet",
            jobId: false,
            attachmentId: false,
            showOriginal: storedShowOriginal(),
            // row of the sheet shown in the original, under the mouse in the preview
            focusedRow: -1,
            // rows left out by themselves (totals, page numbers...) are hidden
            showSkipped: false,
            sheets: [],
            sheetIndex: 0,
            headerRow: 0,
            mode: "create",
            keyField: "",
            document: emptyDocument(),
            mapping: [],
            // field of each column of pictures: {col: field | "__extra__" | false}
            pictureMapping: {},
            source: [],
            kinds: [],
            resolved: [],
            required: [],
            // many2one fields whose missing records can be created: "quick" / "form"
            creatable: {},
            picks: {},
            included: {},
            busy: false,
            progress: null,
            error: "",
            warnings: [],
            result: null,
        });
        this.resolveToken = 0;
        this.loadTarget();
    }

    async loadTarget() {
        this.state.busy = "target";
        try {
            this.state.target = await this.orm.call(ENGINE, "get_target", [this.props.resModel], {
                context: this.props.context,
            });
            this.state.keyField = this.state.target.key_fields[0]?.name || "";
        } finally {
            this.state.busy = false;
        }
    }

    // ------------------------------------------------------------------
    // Getters
    // ------------------------------------------------------------------

    get title() {
        const label = this.state.target?.label;
        return label ? _t("Smart Import: %s", label) : _t("Smart Import");
    }

    /**
     * Context of the direct calls to the paste engine: the matching rules of
     * Smart Import (packaging units...) apply, not only those of "Paste from
     * Excel".
     */
    /**
     * Context to create records of other models (a missing tag, unit,
     * contact): without the defaults of the action ("default_type":
     * "opportunity" of the pipeline is no type of a contact).
     */
    get createContext() {
        return Object.fromEntries(
            Object.entries(this.pasteContext).filter(([key]) => !key.startsWith("default_"))
        );
    }

    get pasteContext() {
        return {
            ...(this.props.context || {}),
            cux_smart_import: true,
            // day or month first in the dates of the file
            cux_date_order: this.sheet.date_order || false,
        };
    }

    get isDocument() {
        return Boolean(this.state.target?.document);
    }

    get rowModel() {
        return this.state.target?.row_model || this.props.resModel;
    }

    /** The partner of the document when it exists already (not one to create). */
    get partnerId() {
        const document = this.state.document;
        return (this.isDocument && document.partnerMode === "existing" && document.partnerId) || false;
    }

    get candidates() {
        return this.state.target?.candidates || [];
    }

    get candidatesByName() {
        return Object.fromEntries(this.candidates.map((cand) => [cand.name, cand]));
    }

    get ignoreChoices() {
        return [{ value: IGNORE, label: _t("Ignore this column") }];
    }

    get ignoreLabel() {
        return _t("Ignore this column");
    }

    get searchPlaceholder() {
        return _t("Search a field...");
    }

    get labelCounts() {
        const counts = {};
        for (const cand of this.candidates) {
            counts[cand.label] = (counts[cand.label] || 0) + 1;
        }
        return counts;
    }

    fieldChoice(cand, col, counts) {
        // the technical name tells apart fields with the same label, and can
        // be searched in debug mode
        let label = cand.label;
        if (odoo.debug || counts[cand.label] > 1) {
            label += ` (${cand.name})`;
        }
        if (cand.custom) {
            label += ` · ${_t("custom")}`;
        }
        const usedBy = this.state.mapping.indexOf(cand.name);
        if (usedBy !== -1 && usedBy !== col) {
            label += ` · ${_t("now in column %s", usedBy + 1)}`;
        }
        return { value: cand.name, label };
    }

    /**
     * Drop-down of a column: the main fields of the import, its other fields,
     * then every other field of the model (custom fields, fields added by
     * other modules), all searchable.
     */
    columnGroups(col) {
        const counts = this.labelCounts;
        const titles = {
            main: _t("Main fields"),
            other: _t("Other fields"),
            all: _t("All other fields"),
        };
        const groups = [];
        for (const group of ["main", "other", "all"]) {
            const choices = this.candidates
                .filter((cand) => (cand.group || (cand.visible ? "main" : "other")) === group)
                .map((cand) => this.fieldChoice(cand, col, counts));
            if (choices.length) {
                groups.push({ label: titles[group], section: "", choices });
            }
        }
        return groups;
    }

    get sheet() {
        return this.state.sheets[this.state.sheetIndex] || { rows: [], images: {} };
    }

    get headerRowOptions() {
        const options = [{ value: -1, label: _t("No header row") }];
        const rows = this.sheet.rows;
        for (let index = 0; index < Math.min(rows.length, 30); index++) {
            const preview = rows[index].filter((cell) => cell.trim()).slice(0, 4).join(" | ");
            if (!preview) {
                continue;
            }
            options.push({
                value: index,
                label: _t("Row %(number)s: %(preview)s", { number: index + 1, preview }),
            });
        }
        return options;
    }

    get firstDataRow() {
        return this.state.headerRow >= 0 ? this.state.headerRow + 1 : 0;
    }

    get header() {
        return this.state.headerRow >= 0 ? this.sheet.rows[this.state.headerRow] : null;
    }

    get headerWidth() {
        return this.header ? this.header.filter((cell) => cell.trim()).length : 0;
    }

    get dataRows() {
        return this.sheet.rows.slice(this.firstDataRow);
    }

    /** A row left out without the user choosing it: empty, a total, a title or a note. */
    isAutoSkipped(rowIndex) {
        return this.state.included[rowIndex] === undefined && !this.isIncluded(rowIndex);
    }

    /** Indexes of the data rows shown in the grid. */
    get previewIndexes() {
        const indexes = [];
        for (let index = 0; index < Math.min(this.dataRows.length, PREVIEW_ROWS); index++) {
            if (this.state.showSkipped || !this.isAutoSkipped(index)) {
                indexes.push(index);
            }
        }
        return indexes;
    }

    get autoSkippedCount() {
        let count = 0;
        for (let index = 0; index < Math.min(this.dataRows.length, PREVIEW_ROWS); index++) {
            if (this.isAutoSkipped(index) && this.state.resolved[index]?.status !== "empty") {
                count++;
            }
        }
        return count;
    }

    get skippedToggleLabel() {
        return this.state.showSkipped
            ? _t("Hide the rows left out")
            : _t("%s rows left out (totals, notes, page numbers): show them", this.autoSkippedCount);
    }

    toggleSkipped() {
        this.state.showSkipped = !this.state.showSkipped;
    }

    get previewRows() {
        return this.dataRows.slice(0, PREVIEW_ROWS);
    }

    get hiddenRowCount() {
        return Math.max(this.dataRows.length - PREVIEW_ROWS, 0);
    }

    get columnIndexes() {
        const width = Math.max(0, ...this.sheet.rows.map((row) => row.length));
        return [...Array(width).keys()];
    }

    get hasImages() {
        return Boolean(this.state.target?.images && Object.keys(this.sheet.images || {}).length);
    }

    get imageRowCount() {
        const first = this.firstDataRow;
        return Object.keys(this.sheet.images || {}).filter((row) => Number(row) >= first).length;
    }

    get hasRememberedLayout() {
        return this.state.source.includes("memory");
    }

    get counts() {
        const counts = { ready: 0, problems: 0, skipped: 0 };
        this.dataRows.forEach((_row, rowIndex) => {
            const status = this.rowStatus(rowIndex);
            if (!this.isIncluded(rowIndex) || status === "empty" || status === "total") {
                counts.skipped++;
            } else if (status === "error") {
                counts.problems++;
            } else if (status !== "pending") {
                counts.ready++;
            }
        });
        return counts;
    }

    get summary() {
        const { ready, problems, skipped } = this.counts;
        return {
            ready: _t("%s ready", ready),
            problems: problems ? _t("%s need attention and will not be imported", problems) : "",
            skipped: skipped ? _t("%s skipped", skipped) : "",
        };
    }

    get applyLabel() {
        const count = this.counts.ready;
        if (this.isDocument) {
            return count === 1
                ? _t("Create the draft with 1 line")
                : _t("Create the draft with %s lines", count);
        }
        return count === 1 ? _t("Import 1 row") : _t("Import %s rows", count);
    }

    get canApply() {
        if (this.state.busy || this.state.step !== "map" || this.counts.ready <= 0) {
            return false;
        }
        if (!this.isDocument) {
            return true;
        }
        const document = this.state.document;
        return document.partnerMode === "new"
            ? Boolean(document.newPartner.name.trim())
            : Boolean(document.partnerId);
    }

    get sizeLabel() {
        const rows = this.dataRows.length;
        if (this.hasImages) {
            return _t("%(rows)s rows, %(pictures)s with pictures", {
                rows,
                pictures: this.imageRowCount,
            });
        }
        return _t("%s rows", rows);
    }

    get hiddenRowsLabel() {
        return _t(
            "The first %(shown)s rows are shown; the %(hidden)s next rows are checked and imported the same way.",
            { shown: PREVIEW_ROWS, hidden: this.hiddenRowCount }
        );
    }

    get resultLabel() {
        const result = this.state.result;
        if (result.document) {
            return _t("%(order)s was created with %(lines)s lines.", {
                order: result.order_name,
                lines: result.lines,
            });
        }
        const { created, updated, images } = result;
        return _t("%(created)s created, %(updated)s updated, %(images)s pictures imported.", {
            created,
            updated,
            images,
        });
    }

    get partnerCreatedLabel() {
        return _t("%s was created.", this.state.result.partner_created);
    }

    get failedLabel() {
        return _t("%s rows were not imported:", this.state.result.errors.length);
    }

    get moreErrorsLabel() {
        return _t("%s more: see the import job.", this.moreErrorCount);
    }

    get fileTotalLabel() {
        const total = this.state.document.total;
        if (total === false || total === null) {
            return "";
        }
        const amount = total.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        return _t("Total of the file: %s", amount);
    }

    get isPurchase() {
        return this.state.target?.document?.partner_role === "vendor";
    }

    get existingPartnerLabel() {
        return this.isPurchase ? _t("Existing vendor") : _t("Existing customer");
    }

    get newPartnerLabel() {
        return this.isPurchase ? _t("New vendor") : _t("New customer");
    }

    get partnerPlaceholder() {
        return this.isPurchase ? _t("Search a vendor...") : _t("Search a customer...");
    }

    /** How the partner was found, for the badge next to it. */
    get partnerMatchInfo() {
        const document = this.state.document;
        if (document.partnerMode !== "existing" || !document.partnerId || document.partnerPicked) {
            return null;
        }
        const infos = {
            exact: { label: _t("Same name"), tone: "success" },
            alias: { label: _t("Chosen last time"), tone: "success" },
            title: { label: _t("Found in the letterhead"), tone: "success" },
            fuzzy: { label: _t("Similar name: check it"), tone: "warning" },
        };
        return infos[document.partnerMatch] || null;
    }

    /** The other partners the name of the file could be. */
    get partnerAlternatives() {
        const document = this.state.document;
        return document.partnerCandidates.filter(([id]) => id !== document.partnerId).slice(0, 3);
    }

    /** What the file says about the partner: its name, address, phone... */
    get partnerFileSummary() {
        const document = this.state.document;
        const details = document.partnerDetails || {};
        const parts = [details.street, details.street2, details.zip, details.country, details.phone, details.email, details.vat];
        return parts.filter(Boolean).join(" · ");
    }

    /** Inputs of the partner to create: the details found first. */
    get newPartnerInputs() {
        const labels = {
            street: _t("Street"),
            street2: _t("Street 2"),
            zip: _t("Zip"),
            city: _t("City"),
            country_id: _t("Country"),
            phone: _t("Phone"),
            email: _t("Email"),
            vat: _t("Tax ID"),
        };
        const details = this.state.document.partnerDetails || {};
        const shown = PARTNER_DETAILS.filter(
            (name) => details[name] || ["street", "country_id", "phone", "email"].includes(name)
        );
        return shown.map((name) => ({ name, label: labels[name] }));
    }

    /** One line summing up the document when its panel is folded. */
    get documentSummary() {
        const document = this.state.document;
        const partner = document.partnerMode === "new"
            ? _t("%s (new)", document.newPartner.name || "?")
            : document.partnerName || _t("no partner");
        const values = document.fields
            .filter((field) => field.value)
            .map((field) => (field.type === "many2one" ? field.display : field.value));
        return [partner, ...values].join(" · ");
    }

    /** The text the file gives for a key field, and where. */
    fieldHint(field) {
        if (!field.text) {
            return "";
        }
        if (field.inferred) {
            // "Unit Price (USD)": a column title; else the amounts ("$ 350.00")
            return field.source_label
                ? _t("From “%s”", field.source_label)
                : _t("From the amounts: %s", field.text);
        }
        return field.source_label ? `${field.source_label}: ${field.text}` : field.text;
    }

    fieldHintClass(field) {
        if (field.text && (field.value === null || field.value === undefined || field.value === false)) {
            return field.inferred ? "text-warning-emphasis" : "text-danger";
        }
        return "text-muted";
    }

    fieldNotFoundLabel(field) {
        return field.inferred ? _t("No match") : _t("Not found");
    }

    get includedInfoCount() {
        return this.state.document.infos.filter((item) => item.included).length
            + this.state.document.extra.filter((item) => item.included).length;
    }

    get partnerLabel() {
        return this.state.target?.document?.partner_label || "";
    }

    get isPdf() {
        return this.state.kind === "pdf";
    }

    get originalUrl() {
        const route = encodeURIComponent(`/web/content/${this.state.attachmentId}`);
        return `/web/static/lib/pdfjs/web/viewer.html?file=${route}#pagemode=none`;
    }

    get originalDownloadUrl() {
        return `/web/content/${this.state.attachmentId}?download=true`;
    }

    get originalRows() {
        return this.sheet.rows.slice(0, ORIGINAL_ROWS);
    }

    get originalHiddenCount() {
        return Math.max(this.sheet.rows.length - ORIGINAL_ROWS, 0);
    }

    get originalHiddenLabel() {
        return _t("The first %(shown)s rows are shown: download the file to see the %(hidden)s others.", {
            shown: ORIGINAL_ROWS,
            hidden: this.originalHiddenCount,
        });
    }

    columnLetter(col) {
        return columnLetter(col);
    }

    /** Thumbnails of the pictures of a cell of the sheet (row of the sheet, not of the data). */
    thumbsAt(sheetRow, col) {
        const image = this.sheet.images?.[String(sheetRow)];
        if (!image) {
            return [];
        }
        if (image.cols) {
            return image.cols[String(col)] || [];
        }
        return col === 0 ? [image.thumb] : [];
    }

    originalRowClass(sheetRow) {
        const classes = [];
        if (sheetRow === this.state.headerRow) {
            classes.push("o_cux_si_orig_header");
        } else if (sheetRow < this.firstDataRow) {
            classes.push("o_cux_si_orig_above");
        }
        if (sheetRow === this.state.focusedRow) {
            classes.push("o_cux_si_orig_focused");
        }
        return classes.join(" ");
    }

    errorLabel(error) {
        return _t("Row %(number)s: %(message)s", { number: error.row + 1, message: error.message });
    }

    get listedErrors() {
        return (this.state.result?.errors || []).slice(0, MAX_LISTED_ERRORS);
    }

    get moreErrorCount() {
        return Math.max((this.state.result?.errors || []).length - MAX_LISTED_ERRORS, 0);
    }

    // ------------------------------------------------------------------
    // Rows and cells
    // ------------------------------------------------------------------

    sheetRow(rowIndex) {
        return this.firstDataRow + rowIndex;
    }

    rowImage(rowIndex) {
        return this.sheet.images?.[String(this.sheetRow(rowIndex))] || null;
    }

    /** Thumbnails of the pictures of a cell: they stay where they are in the file. */
    cellThumbs(rowIndex, col) {
        const image = this.rowImage(rowIndex);
        if (!image) {
            return [];
        }
        if (image.cols) {
            return image.cols[String(col)] || [];
        }
        return col === 0 ? [image.thumb] : [];
    }

    /** Number of data rows with pictures in a column. */
    pictureCount(col) {
        const first = this.firstDataRow;
        let pictures = 0;
        for (const [row, image] of Object.entries(this.sheet.images || {})) {
            if (Number(row) >= first && image.cols?.[String(col)]) {
                pictures++;
            }
        }
        return pictures;
    }

    /** Columns holding pictures: each one can go to an image field. */
    get pictureCols() {
        if (!this.state.target?.images) {
            return [];
        }
        return this.columnIndexes.filter((col) => this.pictureCount(col));
    }

    /** A column that only holds pictures: no text field to choose for it. */
    isPictureColumn(col) {
        if (!this.state.target?.images || this.state.mapping[col]) {
            return false;
        }
        const pictures = this.pictureCount(col);
        if (!pictures) {
            return false;
        }
        const texts = this.dataRows.filter((row) => (row[col] || "").trim()).length;
        return texts <= pictures / 2;
    }

    hasPictures(col) {
        return Boolean(this.state.target?.images && this.pictureCount(col));
    }

    /** Drop-down of the pictures of a column: image fields (custom ones too), extra pictures. */
    get pictureGroups() {
        const choices = (this.state.target?.image_fields || []).map((info) => ({
            value: info.name,
            label:
                info.label +
                (odoo.debug ? ` (${info.name})` : "") +
                (info.custom ? ` · ${_t("custom")}` : ""),
        }));
        const groups = [{ label: _t("Image fields"), section: "", choices }];
        if (this.state.target?.extra_images) {
            groups.push({
                label: _t("Other"),
                section: "",
                choices: [{ value: EXTRA_PICTURES, label: this.state.target.extra_images }],
            });
        }
        return groups;
    }

    get pictureIgnoreChoices() {
        return [{ value: IGNORE, label: _t("Do not import the pictures") }];
    }

    get pictureIgnoreLabel() {
        return _t("Pictures not imported");
    }

    pictureValue(col) {
        return this.state.pictureMapping[String(col)] || null;
    }

    onPictureChange(col, value) {
        const target = value && value !== IGNORE ? value : false;
        const mapping = { ...this.state.pictureMapping };
        if (target && target !== EXTRA_PICTURES) {
            // a field holds the pictures of one column
            for (const [other, current] of Object.entries(mapping)) {
                if (current === target) {
                    mapping[other] = false;
                }
            }
        }
        mapping[String(col)] = target;
        this.state.pictureMapping = mapping;
    }

    pickKey(col, text) {
        return `${col}${KEY_SEPARATOR}${(text || "").trim()}`;
    }

    getPick(col, text) {
        return this.state.picks[this.pickKey(col, text)];
    }

    getCell(rowIndex, col) {
        const cell = this.state.resolved[rowIndex]?.cells?.[String(col)];
        if (!cell) {
            return null;
        }
        const cand = this.candidatesByName[this.state.mapping[col]];
        if (cand?.type === "many2one") {
            const pick = this.getPick(col, this.dataRows[rowIndex][col]);
            if (pick) {
                return {
                    ...cell,
                    status: "ok",
                    value: pick.id,
                    display: pick.display_name,
                    message: "",
                    picked: true,
                };
            }
        }
        return cell;
    }

    /** "quick" (from the name in the file), "form" (from its form only) or false. */
    creatable(col) {
        if (this.isTagColumn(col)) {
            return "quick"; // tags, categories: checked when they are created
        }
        return this.isPickable(col) ? this.state.creatable[this.state.mapping[col]] || false : false;
    }

    /** A column of tags (many2many): a cell may name several records ("重点客户, 文具"). */
    isTagColumn(col) {
        return this.columnType(col) === "many2many";
    }

    isUnmatched(cell) {
        return !cell.picked && (cell.value === null || cell.value === undefined) && cell.status !== "ok";
    }

    /** The names of a column that match no record, on the rows to import. */
    missingTexts(col) {
        if (this.isTagColumn(col)) {
            return this.missingTags(col);
        }
        if (!this.isPickable(col)) {
            return [];
        }
        const texts = new Set();
        this.dataRows.forEach((row, rowIndex) => {
            if (!this.isIncluded(rowIndex)) {
                return;
            }
            const cell = this.getCell(rowIndex, col);
            const text = (row[col] || "").trim();
            if (cell && text && this.isUnmatched(cell) && !cell.candidates?.length) {
                texts.add(text);
            }
        });
        return [...texts];
    }

    /** The names of a column of tags that match no record: the ones the message of their cell lists. */
    missingTags(col) {
        const names = new Set();
        this.dataRows.forEach((row, rowIndex) => {
            if (!this.isIncluded(rowIndex)) {
                return;
            }
            const cell = this.getCell(rowIndex, col);
            if (!cell || cell.status !== "error" || !cell.message) {
                return;
            }
            for (const name of (row[col] || "").split(/[,，;；、|\n]+/)) {
                const text = name.trim();
                if (text && cell.message.includes(text)) {
                    names.add(text);
                }
            }
        });
        return [...names];
    }

    missingLabel(texts) {
        return texts.length === 1 ? _t("1 name not found") : _t("%s names not found", texts.length);
    }

    /** Create the records a column names, from their names. */
    async createMissing(col, texts) {
        const fname = this.state.mapping[col];
        this.state.busy = "create";
        let result;
        try {
            result = await this.orm.call(
                this.isTagColumn(col) ? ENGINE : PASTE_ENGINE,
                this.isTagColumn(col) ? "create_missing_tags" : "create_missing",
                [this.rowModel, fname, texts],
                { context: this.createContext }
            );
        } finally {
            this.state.busy = false;
        }
        const created = Object.keys(result.created).length;
        const errors = Object.entries(result.errors);
        if (created) {
            this.notification.add(
                created === 1 ? _t("1 record created.") : _t("%s records created.", created),
                { type: "success" }
            );
        }
        if (errors.length) {
            this.notification.add(
                errors.slice(0, 3).map(([text, message]) => `${text}: ${message}`).join("\n"),
                { type: "danger", sticky: true }
            );
        }
        await this.resolve();
    }

    /** "Create them all": every name of the column that matches nothing. */
    createAllMissing(col) {
        const texts = this.missingTexts(col);
        const cand = this.candidatesByName[this.state.mapping[col]];
        if (!texts.length) {
            return;
        }
        const shown = texts.slice(0, 12).join("\n") + (texts.length > 12 ? "\n..." : "");
        this.dialog.add(ConfirmationDialog, {
            title: _t("Create: %s", cand.label),
            body:
                (texts.length === 1
                    ? _t("1 new record will be created with this name:")
                    : _t("%s new records will be created with these names:", texts.length)) +
                "\n\n" +
                shown,
            confirmLabel: _t("Create"),
            confirm: () => this.createMissing(col, texts),
            cancelLabel: _t("Cancel"),
            cancel: () => {},
        });
    }

    /** Open the form of a new record, filled with the name of the file. */
    createAndEdit(rowIndex, col) {
        const cand = this.candidatesByName[this.state.mapping[col]];
        const text = (this.dataRows[rowIndex][col] || "").trim();
        this.dialog.add(FormViewDialog, {
            resModel: cand.relation,
            title: _t("Create: %s", cand.label),
            context: { default_name: text },
            onRecordSaved: async (record) => {
                const [saved] = await this.orm.webRead(cand.relation, [record.resId], {
                    specification: { display_name: {} },
                });
                this.setPick(col, text, { id: saved.id, display_name: saved.display_name });
            },
        });
    }

    isPickable(col) {
        return this.candidatesByName[this.state.mapping[col]]?.type === "many2one";
    }

    /**
     * Fields whose value, when the file gives one, must be found: units
     * (5 boxes are not 5 units) and required relations (a category...).
     * Leaving them out would import the default instead.
     */
    mustMatch(fname) {
        const cand = this.candidatesByName[fname];
        return Boolean(cand && cand.type === "many2one" && (cand.relation === "uom.uom" || cand.required));
    }

    rowStatus(rowIndex) {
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
            if (!cell || cell.value === null || cell.value === undefined) {
                if (required || (cell && this.mustMatch(fname))) {
                    // a unit ("盒") or a required record that the file names
                    // but that is not found: never imported with a default
                    status = "error";
                } else if (cell && status === "ok") {
                    status = "warning";
                }
            } else if (cell.status !== "ok" && status === "ok") {
                status = "warning";
            }
        });
        return status;
    }

    /** Status shown next to the check box: nothing for a row that is not imported. */
    rowIcon(rowIndex) {
        const status = this.rowStatus(rowIndex);
        return this.isIncluded(rowIndex) || status === "total" ? status : "skipped";
    }

    rowMessage(rowIndex) {
        const resolved = this.state.resolved[rowIndex];
        if (!resolved) {
            return "";
        }
        if (this.isNoiseRow(rowIndex) && this.state.included[rowIndex] === undefined) {
            return _t("A title, a note or a repeated header: it is not imported.");
        }
        if (this.rowStatus(rowIndex) === "error" && !resolved.message) {
            return _t("This row needs attention: it is not imported.");
        }
        return resolved.message || "";
    }

    /**
     * Rows that are not data: the header row printed again on the next page,
     * and a note or title of a single cell below a table of several columns.
     */
    isNoiseRow(rowIndex) {
        const row = this.dataRows[rowIndex] || [];
        const header = this.header;
        if (header && header.some((cell) => cell.trim())) {
            const same = row.every((cell, col) => (cell || "").trim() === (header[col] || "").trim());
            if (same) {
                return true;
            }
        }
        const filled = row.filter((cell) => (cell || "").trim()).length;
        return this.headerWidth >= 3 && filled === 1;
    }

    isIncluded(rowIndex) {
        const choice = this.state.included[rowIndex];
        if (choice !== undefined) {
            return choice;
        }
        const status = this.state.resolved[rowIndex]?.status;
        return status !== "empty" && status !== "total" && !this.isNoiseRow(rowIndex);
    }

    rowClass(rowIndex) {
        const focused = this.state.focusedRow === this.sheetRow(rowIndex) ? " o_cux_si_row_focused" : "";
        if (!this.isIncluded(rowIndex)) {
            return "o_cux_si_row_skipped" + focused;
        }
        return `o_cux_si_row_${this.rowStatus(rowIndex)}` + focused;
    }

    cellClass(rowIndex, col) {
        return [this.cellStatusClass(rowIndex, col), this.isNumberColumn(col) ? "text-end" : ""].join(" ");
    }

    cellStatusClass(rowIndex, col) {
        if (this.isPictureColumn(col)) {
            return this.pictureValue(col) ? "" : "o_cux_si_cell_ignored";
        }
        if (!this.state.mapping[col]) {
            return "o_cux_si_cell_ignored";
        }
        if (!this.isIncluded(rowIndex)) {
            return ""; // not imported: the row is greyed out, its cells are not checked
        }
        const cell = this.getCell(rowIndex, col);
        if (!cell) {
            return "";
        }
        if (cell.picked) {
            return "o_cux_si_cell_picked";
        }
        return cell.status === "ok" ? "" : `o_cux_si_cell_${cell.status}`;
    }

    /** Columns shown in the grid: the empty ones (no title, no value) are left out. */
    get gridColumns() {
        const header = this.header || [];
        const rows = this.dataRows;
        return this.columnIndexes.filter(
            (col) =>
                (header[col] || "").trim() ||
                this.state.mapping[col] ||
                this.hasPictures(col) ||
                rows.some((row) => (row[col] || "").trim())
        );
    }

    columnType(col) {
        return this.candidatesByName[this.state.mapping[col]]?.type || false;
    }

    /** Width of a column, by the type of its field. */
    columnClass(col) {
        if (this.isPictureColumn(col)) {
            return "o_cux_si_col_pic";
        }
        const type = this.columnType(col);
        if (!type) {
            return "o_cux_si_col_ignored";
        }
        if (NUMBER_TYPES.includes(type)) {
            return "o_cux_si_col_num";
        }
        if (["date", "datetime"].includes(type)) {
            return "o_cux_si_col_date";
        }
        if (["selection", "boolean"].includes(type)) {
            return "o_cux_si_col_short";
        }
        if (["many2one", "many2many"].includes(type)) {
            return "o_cux_si_col_rel";
        }
        return "o_cux_si_col_text";
    }

    isNumberColumn(col) {
        return NUMBER_TYPES.includes(this.columnType(col));
    }

    /**
     * What a cell shows, on one line: the text of the file and, when the
     * record or value found differs, what is imported ("pcs → Units").
     */
    cellView(rowIndex, col) {
        const text = (this.dataRows[rowIndex][col] || "").trim();
        const view = { source: "", value: text, warning: "", picked: false, change: false, pick: false };
        if (!this.state.mapping[col] || !this.isIncluded(rowIndex)) {
            return view;
        }
        const cell = this.getCell(rowIndex, col);
        if (!cell) {
            return view;
        }
        const type = this.columnType(col);
        if (cell.picked) {
            return { ...view, source: text, value: cell.display, picked: true };
        }
        if (this.isUnmatched(cell) && this.isPickable(col)) {
            // a select under the text: choose, search or create the record
            return { ...view, pick: this.state.busy !== "apply", warning: cell.message || "" };
        }
        const display = (cell.display || "").trim();
        if (display && display !== text && !NUMBER_TYPES.includes(type)) {
            const shown = display.toLowerCase().includes(text.toLowerCase());
            Object.assign(view, { source: shown ? "" : text, value: display });
        }
        if (cell.status !== "ok") {
            view.warning = cell.message || "";
            view.change = this.isPickable(col) && Boolean(display);
        }
        return view;
    }

    cellTitle(rowIndex, col) {
        const view = this.cellView(rowIndex, col);
        const parts = [view.source ? `${view.source} → ${view.value}` : view.value];
        if (view.warning) {
            parts.push(view.warning);
        }
        return parts.filter(Boolean).join("\n");
    }

    rowNumber(rowIndex) {
        return this.sheetRow(rowIndex) + 1;
    }

    get gridHelp() {
        return _t(
            "Columns are shown as in the file. Click a column title to choose its field among all the fields (type to search), or \"Ignore this column\". Red cells could not be matched: pick the right record, create it, or uncheck the row."
        );
    }

    /** Amount of the lines to import (quantity x price, less the discount), or null. */
    get linesTotal() {
        if (!this.isDocument) {
            return null;
        }
        const mapping = this.state.mapping;
        const qtyCol = mapping.findIndex((fname) => QTY_FIELDS.includes(fname));
        const priceCol = mapping.indexOf("price_unit");
        if (qtyCol < 0 || priceCol < 0) {
            return null;
        }
        const discountCol = mapping.indexOf("discount");
        let total = 0;
        this.dataRows.forEach((_row, rowIndex) => {
            if (!this.isIncluded(rowIndex) || !["ok", "warning"].includes(this.rowStatus(rowIndex))) {
                return;
            }
            const number = (col) => {
                const value = col >= 0 ? this.getCell(rowIndex, col)?.value : null;
                return typeof value === "number" ? value : 0;
            };
            const discount = discountCol >= 0 ? number(discountCol) : 0;
            total += number(qtyCol) * number(priceCol) * (1 - discount / 100);
        });
        return Math.round(total * 100) / 100;
    }

    formatAmount(amount) {
        return amount.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    get linesTotalLabel() {
        return _t("Lines: %s", this.formatAmount(this.linesTotal));
    }

    /** "same" / "different" / "" when the file gives no total. */
    get totalCheck() {
        const fileTotal = this.state.document.total;
        if (this.linesTotal === null || fileTotal === false || fileTotal === null) {
            return "";
        }
        return Math.abs(fileTotal - this.linesTotal) < 0.02 ? "same" : "different";
    }

    get totalDifferentLabel() {
        return _t(
            "The total of the file is %s: it may include taxes, it is checked again once the draft is created.",
            this.formatAmount(this.state.document.total)
        );
    }

    columnHint(col) {
        if (this.header) {
            return this.header[col] || "";
        }
        if (this.state.source[col] === "content") {
            return _t("guessed from the content");
        }
        return "";
    }

    inputType(field) {
        if (field.type === "date" || field.type === "datetime") {
            return "date";
        }
        return "text";
    }

    // ------------------------------------------------------------------
    // Server calls
    // ------------------------------------------------------------------

    async onFileChange(ev) {
        const file = ev.target.files?.[0];
        ev.target.value = "";
        if (!file) {
            return;
        }
        if (file.size > this.state.target.max_file_size) {
            this.state.error = _t("The file is too large: the limit is %s MB.",
                Math.floor(this.state.target.max_file_size / (1024 * 1024)));
            return;
        }
        this.state.error = "";
        this.state.busy = "parse";
        try {
            const dataUrl = await getDataURLFromFile(file);
            const data = dataUrl.slice(dataUrl.indexOf(",") + 1);
            const result = await this.orm.call(ENGINE, "parse", [this.props.resModel, file.name, data], {
                context: this.props.context,
            });
            this.state.filename = file.name;
            this.state.kind = result.kind;
            this.state.jobId = result.job_id;
            this.state.attachmentId = result.attachment_id || false;
            this.state.focusedRow = -1;
            this.state.sheets = result.sheets;
            this.state.warnings = result.warnings || [];
            this.state.sheetIndex = result.default_sheet || 0;
            this.state.headerRow = this.sheet.header_row;
            this.setDocument(this.sheet.document);
            this.state.step = "map";
        } catch (error) {
            this.state.busy = false;
            throw error;
        }
        this.state.busy = false;
        await this.analyze();
    }

    setDocument(found) {
        const document = emptyDocument();
        if (found) {
            const partner = found.partner || {};
            const details = partner.details || {};
            const newPartner = { name: partner.text || "" };
            for (const name of PARTNER_DETAILS) {
                if (details[name]) {
                    newPartner[name] = details[name];
                }
            }
            if (details.country_id) {
                newPartner.country_id = details.country_id;
            }
            Object.assign(document, {
                // a partner found is used; a name that matches nobody is
                // created, unless it looks like some partners
                partnerMode:
                    !partner.partner_id && partner.text && !(partner.candidates || []).length
                        ? "new"
                        : "existing",
                partnerId: partner.partner_id || false,
                partnerName: partner.display_name || "",
                partnerText: partner.text || "",
                partnerMatch: partner.match || "none",
                partnerCandidates: partner.candidates || [],
                partnerDetails: details,
                newPartner,
                values: { ...(found.values || {}) },
                fields: (found.fields || []).map((field) => ({ ...field })),
                extra: (found.extra || []).map((item) => ({ ...item, included: true })),
                infos: (found.infos || []).map((item) => ({ ...item, included: true })),
                note: "",
                total: found.total ?? false,
            });
        }
        this.state.document = document;
    }

    async loadDocument() {
        if (!this.isDocument) {
            return;
        }
        const found = await this.orm.call(
            ENGINE,
            "extract_document",
            [this.state.jobId, this.state.sheetIndex, this.state.headerRow],
            { context: this.props.context }
        );
        this.setDocument(found);
    }

    async analyze() {
        this.state.busy = "analyze";
        this.state.picks = {};
        this.state.included = {};
        this.state.resolved = [];
        const rows = this.header ? [this.header, ...this.dataRows] : this.dataRows;
        try {
            const result = await this.orm.call(
                ENGINE,
                "analyze",
                [this.props.resModel, rows, Boolean(this.header), this.partnerId],
                { picture_cols: this.pictureCols, context: this.props.context }
            );
            this.state.mapping = result.mapping;
            this.state.pictureMapping = result.picture_mapping || {};
            this.state.source = result.source;
            this.state.kinds = result.kinds;
        } finally {
            this.state.busy = false;
        }
        await this.resolve();
    }

    async resolve() {
        const token = ++this.resolveToken;
        this.state.busy = "resolve";
        try {
            const resolved = [];
            let required = [];
            let creatable = {};
            for (const chunk of chunks(this.dataRows, RESOLVE_CHUNK)) {
                const result = await this.orm.call(
                    PASTE_ENGINE,
                    "resolve",
                    [this.rowModel, chunk, this.state.mapping],
                    { partner_id: this.partnerId, context: this.pasteContext }
                );
                if (token !== this.resolveToken) {
                    return;
                }
                resolved.push(...result.rows);
                required = result.required;
                creatable = result.creatable || {};
            }
            this.state.resolved = resolved;
            this.state.required = required;
            this.state.creatable = creatable;
        } finally {
            if (token === this.resolveToken) {
                this.state.busy = false;
            }
        }
    }

    async remember() {
        const picks = Object.entries(this.state.picks).map(([key, record]) => {
            const [col, text] = key.split(KEY_SEPARATOR);
            return { field: this.state.mapping[Number(col)], text, res_id: record.id };
        });
        try {
            await this.orm.call(
                ENGINE,
                "remember",
                [
                    this.state.jobId,
                    this.header || [],
                    this.state.kinds,
                    this.state.mapping,
                    picks.filter((pick) => pick.field),
                ],
                { partner_id: this.partnerId, context: this.props.context }
            );
        } catch (error) {
            // the layout memory is a convenience: never fail the import on it
            console.warn("Smart Import: could not remember the layout", error);
        }
    }

    // ------------------------------------------------------------------
    // Handlers
    // ------------------------------------------------------------------

    onModeChange(ev) {
        this.state.mode = ev.target.value;
    }

    onKeyFieldChange(ev) {
        this.state.keyField = ev.target.value;
    }

    async onSheetChange(ev) {
        this.state.sheetIndex = Number(ev.target.value);
        this.state.headerRow = this.sheet.header_row;
        await this.loadDocument();
        await this.analyze();
    }

    async onHeaderRowChange(ev) {
        this.state.headerRow = Number(ev.target.value);
        await this.loadDocument();
        await this.analyze();
    }

    onChooseOtherFile() {
        this.state.step = "upload";
        this.state.sheets = [];
        this.state.resolved = [];
        this.state.error = "";
        this.state.warnings = [];
        this.state.document = emptyDocument();
    }

    setFieldValue(role, value, display) {
        this.state.document.fields = this.state.document.fields.map((field) =>
            field.role === role ? { ...field, value, display, extra: {} } : field
        );
    }

    /** A record chosen for a key field (payment terms, salesperson...). */
    async setFieldRecord(field, resId) {
        let display = "";
        if (resId) {
            const [record] = await this.orm.webRead(field.relation, [resId], {
                specification: { display_name: {} },
            });
            display = record?.display_name || "";
        }
        this.setFieldValue(field.role, resId || null, display);
    }

    fieldDomain(field) {
        return field.relation === "res.users" ? [["share", "=", false]] : [];
    }

    toggleDocument() {
        this.state.document.open = !this.state.document.open;
    }

    toggleInfo(index) {
        this.state.document.infos = this.state.document.infos.map((item, i) =>
            i === index ? { ...item, included: !item.included } : item
        );
    }

    /** Use a partner of the database, or create the one of the file. */
    async setPartnerMode(mode) {
        if (this.state.document.partnerMode === mode) {
            return;
        }
        this.state.document.partnerMode = mode;
        // the names learned for a partner are used to match the lines
        await this.resolve();
    }

    setNewPartnerValue(name, value) {
        this.state.document.newPartner = { ...this.state.document.newPartner, [name]: value };
    }

    async onPartnerSelected(resId) {
        if (!resId) {
            Object.assign(this.state.document, { partnerId: false, partnerName: "", partnerPicked: true });
            await this.resolve();
            return;
        }
        const [record] = await this.orm.webRead("res.partner", [resId], {
            specification: { display_name: {} },
        });
        await this.setPartner(record);
    }

    /** The form of the new partner, filled with what the file says. */
    editNewPartner() {
        const values = this.state.document.newPartner;
        const context = { ...(this.props.context || {}), default_is_company: true };
        for (const [name, value] of Object.entries(values)) {
            if (value) {
                context[`default_${name}`] = value;
            }
        }
        context[this.isPurchase ? "default_supplier_rank" : "default_customer_rank"] = 1;
        this.dialog.add(FormViewDialog, {
            resModel: "res.partner",
            title: this.newPartnerLabel,
            context,
            onRecordSaved: async (record) => {
                const [saved] = await this.orm.webRead("res.partner", [record.resId], {
                    specification: { display_name: {} },
                });
                this.state.document.partnerMode = "existing";
                await this.setPartner(saved);
            },
        });
    }

    toggleOriginal() {
        this.state.showOriginal = !this.state.showOriginal;
        storeShowOriginal(this.state.showOriginal);
    }

    /** Show in the original the row under the mouse in the preview. */
    focusRow(rowIndex) {
        if (!this.state.showOriginal || this.isPdf) {
            return;
        }
        const sheetRow = this.sheetRow(rowIndex);
        if (sheetRow === this.state.focusedRow) {
            return;
        }
        this.state.focusedRow = sheetRow;
        const row = document.querySelector(`.o_cux_si_original_sheet tr[data-row="${sheetRow}"]`);
        row?.scrollIntoView({ block: "nearest" });
    }

    toggleExtra(name) {
        this.state.document.extra = this.state.document.extra.map((item) =>
            item.name === name ? { ...item, included: !item.included } : item
        );
    }

    onNoteChange(ev) {
        this.state.document.note = ev.target.value;
    }

    async setPartner(partner, picked = true) {
        Object.assign(this.state.document, {
            partnerMode: "existing",
            partnerId: partner.id,
            partnerName: partner.display_name,
            partnerPicked: picked,
            partnerMatch: picked ? "picked" : this.state.document.partnerMatch,
        });
        // names learned for this partner are used to match the lines
        await this.resolve();
    }

    /** The notes kept in the chatter: the infos of the file checked, then the notes typed. */
    get documentNote() {
        const document = this.state.document;
        const lines = document.infos
            .filter((item) => item.included)
            .map((item) => (item.label ? `${item.label}: ${item.value}` : item.value));
        if (document.note.trim()) {
            lines.push(document.note.trim());
        }
        return lines.join("\n");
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
        this.state.picks = Object.fromEntries(
            Object.entries(this.state.picks).filter(([key]) => !key.startsWith(prefix))
        );
        this.state.mapping = mapping;
        this.state.source = source;
        this.resolve();
    }

    toggleRow(rowIndex) {
        this.state.included = { ...this.state.included, [rowIndex]: !this.isIncluded(rowIndex) };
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
            this.createMissing(col, [text]);
        } else if (value === "__create_edit") {
            this.createAndEdit(rowIndex, col);
        } else {
            const cell = this.state.resolved[rowIndex].cells[String(col)];
            const candidate = cell.candidates.find(([id]) => String(id) === value);
            if (candidate) {
                this.setPick(col, text, { id: candidate[0], display_name: candidate[1] });
            }
        }
    }

    searchMore(rowIndex, col) {
        const cand = this.candidatesByName[this.state.mapping[col]];
        const text = (this.dataRows[rowIndex][col] || "").trim();
        this.dialog.add(SelectCreateDialog, {
            resModel: cand.relation,
            title: _t("Select: %s", cand.label),
            multiSelect: false,
            noCreate: true,
            context: this.props.context || {},
            dynamicFilters: text
                ? [
                      {
                          description: _t("Quick search: %s", text),
                          domain: [["display_name", "ilike", text]],
                      },
                  ]
                : [],
            onSelected: async ([resId]) => {
                if (!resId) {
                    return;
                }
                const [record] = await this.orm.webRead(cand.relation, [resId], {
                    specification: { display_name: {} },
                });
                this.setPick(col, text, { id: record.id, display_name: record.display_name });
            },
        });
    }

    setPick(col, text, record) {
        this.state.picks = { ...this.state.picks, [this.pickKey(col, text)]: record };
    }

    clearPick(col, text) {
        const key = this.pickKey(col, text);
        this.state.picks = Object.fromEntries(
            Object.entries(this.state.picks).filter(([k]) => k !== key)
        );
    }

    collectRows() {
        const rows = [];
        this.dataRows.forEach((_row, rowIndex) => {
            if (!this.isIncluded(rowIndex) || !["ok", "warning"].includes(this.rowStatus(rowIndex))) {
                return;
            }
            const values = {};
            this.state.mapping.forEach((fname, col) => {
                const cell = fname && this.getCell(rowIndex, col);
                if (cell && cell.value !== null && cell.value !== undefined) {
                    values[fname] = cell.value;
                }
            });
            rows.push({ row: this.sheetRow(rowIndex), values });
        });
        return rows;
    }

    async onApply() {
        if (!this.canApply) {
            return;
        }
        if (this.isDocument) {
            return this.applyDocument();
        }
        const rows = this.collectRows();
        const options = {
            mode: this.state.mode,
            // every mode but "create" finds existing records with the key
            key_field: this.state.mode !== "create" ? this.state.keyField : false,
            sheet_name: this.sheet.name,
            picture_mapping: Object.fromEntries(
                this.pictureCols
                    .filter((col) => this.pictureValue(col))
                    .map((col) => [String(col), this.pictureValue(col)])
            ),
        };
        const total = { created: 0, updated: 0, images: 0, errors: [], warnings: [] };
        this.state.busy = "apply";
        this.state.progress = { done: 0, total: rows.length };
        try {
            let done = 0;
            for (const chunk of chunks(rows, IMPORT_CHUNK)) {
                const result = await this.orm.call(
                    ENGINE,
                    "import_rows",
                    [this.state.jobId, this.state.sheetIndex, this.state.headerRow, chunk, options],
                    { context: this.props.context }
                );
                total.created += result.created;
                total.updated += result.updated;
                total.images += result.images;
                total.errors.push(...result.errors);
                total.warnings.push(...result.warnings);
                done += chunk.length;
                this.state.progress = { done, total: rows.length };
            }
        } finally {
            this.state.busy = false;
            this.state.progress = null;
        }
        await this.remember();
        this.state.result = total;
        this.state.step = "done";
        this.props.onDone?.();
    }

    async applyDocument() {
        const rows = this.collectRows();
        const document = this.state.document;
        const priceCol = this.state.mapping.indexOf("price_unit");
        const creating = document.partnerMode === "new";
        const newPartner = {};
        for (const [name, value] of Object.entries(document.newPartner)) {
            if (value) {
                newPartner[name] = typeof value === "string" ? value.trim() : value;
            }
        }
        const header = {
            partner_id: creating ? false : document.partnerId,
            new_partner: creating ? newPartner : false,
            partner_text: document.partnerText,
            remember_partner: !creating && document.partnerPicked && Boolean(document.partnerText),
            values: document.values,
            fields: Object.fromEntries(document.fields.map((field) => [field.role, field.value ?? null])),
            field_extras: Object.assign({}, ...document.fields.map((field) => field.extra || {})),
            extra: document.extra
                .filter((item) => item.included)
                .map(({ name, value }) => ({ name, value })),
            note: this.documentNote,
            total: document.total,
            // the title tells whether the prices include taxes ("含税单价")
            price_title: priceCol >= 0 && this.header ? this.header[priceCol] || "" : "",
        };
        this.state.busy = "apply";
        let result;
        try {
            result = await this.orm.call(
                ENGINE,
                "import_document",
                [this.state.jobId, this.state.sheetIndex, this.state.headerRow, header, rows],
                { options: { sheet_name: this.sheet.name }, context: this.props.context }
            );
        } finally {
            this.state.busy = false;
        }
        await this.remember();
        this.state.result = { ...result, document: true, created: 1 };
        this.state.step = "done";
        this.props.onDone?.();
    }

    async onUndo() {
        this.state.busy = "undo";
        try {
            await this.orm.call(ENGINE, "undo", [this.state.jobId], { context: this.props.context });
        } finally {
            this.state.busy = false;
        }
        this.state.result = { ...this.state.result, undone: true };
        this.props.onDone?.();
    }

    async onOpenOrder() {
        await this.action.doAction({
            type: "ir.actions.act_window",
            res_model: this.props.resModel,
            res_id: this.state.result.order_id,
            views: [[false, "form"]],
            target: "current",
        });
        this.props.close();
    }

    async onOpenJob() {
        await this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "cux.smart.import.job",
            res_id: this.state.jobId,
            views: [[false, "form"]],
            target: "current",
        });
        this.props.close();
    }
}
