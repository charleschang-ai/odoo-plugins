import { _t } from "@web/core/l10n/translation";

/**
 * Turn the warnings o-spreadsheet prints while it converts an xlsx file into
 * short explanations for the user, one per kind of loss.
 *
 * @param {string[]} warnings
 * @returns {string[]}
 */
export function explainImportWarnings(warnings) {
    const fonts = new Set();
    const numberFormats = new Set();
    const conditionalFormats = new Set();
    const validations = new Set();
    const others = [];
    let borders = false;
    let fills = false;
    let alignments = false;
    let parsing = false;
    for (const warning of warnings) {
        let match;
        if ((match = warning.match(/^Font "(.*)" is not yet supported/))) {
            fonts.add(match[1]);
        } else if ((match = warning.match(/^Number format "(.*)" is not yet supported/))) {
            if (!match[1].startsWith("nmFmtId")) {
                numberFormats.add(match[1]);
            }
        } else if ((match = warning.match(/^Conditional format type "(.*)" is not yet supported/))) {
            conditionalFormats.add(match[1]);
        } else if ((match = warning.match(/^(.*) data validation rules are not yet supported/))) {
            validations.add(match[1]);
        } else if (/^(Border style|Diagonal Borders)/.test(warning)) {
            borders = true;
        } else if (/^Fill Style/.test(warning)) {
            fills = true;
        } else if (/^(Horizontal|Vertical) Alignment/.test(warning)) {
            alignments = true;
        } else if (/^Error when parsing/.test(warning)) {
            parsing = true;
        } else if (warning.trim()) {
            others.push(warning.split("\n")[0]);
        }
    }
    const notes = [];
    if (fonts.size) {
        notes.push(
            _t("Every text is shown in Arial (the file uses: %(fonts)s).", {
                fonts: [...fonts].join(", "),
            })
        );
    }
    if (alignments) {
        notes.push(
            _t(
                "Distributed, justified, fill and centered-across-selection alignments become left or center alignments."
            )
        );
    }
    if (borders) {
        notes.push(
            _t("Double, dash-dot and hair borders become thin lines, diagonal borders are lost.")
        );
    }
    if (fills) {
        notes.push(_t("Pattern and gradient fills become plain colors or are lost."));
    }
    if (numberFormats.size) {
        notes.push(
            _t("These number formats are shown as General: %(formats)s", {
                formats: [...numberFormats].join("  "),
            })
        );
    }
    if (conditionalFormats.size) {
        notes.push(
            _t("These conditional formats are not kept: %(types)s", {
                types: [...conditionalFormats].join(", "),
            })
        );
    }
    if (validations.size) {
        notes.push(
            _t("These data validation rules are not kept: %(types)s", {
                types: [...validations].join(", "),
            })
        );
    }
    if (parsing) {
        notes.push(_t("Some parts of the file could not be read and were skipped."));
    }
    notes.push(...others);
    return notes;
}
