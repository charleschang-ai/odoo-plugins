/**
 * Parse the tab-separated text that spreadsheets (Excel, WPS, Google Sheets,
 * LibreOffice) put in the clipboard when cells are copied.
 *
 * A cell containing a tab, a line break or a double quote is wrapped in double
 * quotes, with its quotes doubled. Fully empty rows are dropped and empty
 * columns at the right are trimmed, so that every row has the same width.
 *
 * @param {string} text
 * @returns {string[][]}
 */
/**
 * Position of the quote closing the quoted cell that starts at `start`, or -1
 * when the cell is not quoted after all: a cell typed as `"Pro" desk`, or a
 * quote never closed, is kept as typed instead of swallowing the next cells.
 */
function closingQuote(source, start) {
    for (let i = start + 1; i < source.length; i++) {
        if (source[i] !== '"') {
            continue;
        }
        if (source[i + 1] === '"') {
            i++;
            continue;
        }
        const next = source[i + 1];
        return next === undefined || next === "\t" || next === "\n" ? i : -1;
    }
    return -1;
}

export function parseClipboardTable(text) {
    const source = (text || "").replace(/\r\n?/g, "\n");
    const rows = [];
    let row = [];
    let cell = "";
    let quoted = false;
    let atCellStart = true;
    for (let i = 0; i < source.length; i++) {
        const char = source[i];
        if (quoted) {
            if (char === '"') {
                if (source[i + 1] === '"') {
                    cell += '"';
                    i++;
                } else {
                    quoted = false;
                }
            } else {
                cell += char;
            }
            continue;
        }
        if (char === '"' && atCellStart && closingQuote(source, i) !== -1) {
            quoted = true;
            atCellStart = false;
        } else if (char === "\t") {
            row.push(cell);
            cell = "";
            atCellStart = true;
        } else if (char === "\n") {
            row.push(cell);
            rows.push(row);
            row = [];
            cell = "";
            atCellStart = true;
        } else {
            cell += char;
            atCellStart = false;
        }
    }
    if (cell !== "" || row.length) {
        row.push(cell);
        rows.push(row);
    }
    const filled = rows.filter((r) => r.some((c) => c.trim() !== ""));
    let width = 0;
    for (const r of filled) {
        let n = r.length;
        while (n > 0 && r[n - 1].trim() === "") {
            n--;
        }
        width = Math.max(width, n);
    }
    return filled.map((r) => {
        const cells = r.slice(0, width);
        while (cells.length < width) {
            cells.push("");
        }
        return cells;
    });
}

/**
 * Whether a paste holds several spreadsheet cells (rather than a single value
 * or a paragraph of text, which must be pasted into the focused field as usual).
 *
 * @param {string} text the text/plain content of the clipboard
 * @param {string} [html] the text/html content of the clipboard
 */
export function isTablePaste(text, html) {
    if (!text || !text.trim()) {
        return false;
    }
    const fromSheet = text.includes("\t") || /<table[\s>]/i.test(html || "");
    if (!fromSheet) {
        return false;
    }
    const rows = parseClipboardTable(text);
    return rows.length > 0 && rows.length * rows[0].length > 1;
}
