import { describe, expect, test } from "@odoo/hoot";

import { isTablePaste, parseClipboardTable } from "@cux_excel_paste/js/clipboard";

describe.current.tags("headless");

test("parse rows copied from Excel", () => {
    const text = "Product\tQty\tPrice\r\nDesk\t2\t100\r\nChair\t4\t35.5\r\n";
    expect(parseClipboardTable(text)).toEqual([
        ["Product", "Qty", "Price"],
        ["Desk", "2", "100"],
        ["Chair", "4", "35.5"],
    ]);
});

test("quoted cells keep their line breaks, tabs and quotes", () => {
    const text = 'Desk\t"Oak top\nsteel legs"\t2\nChair\t"12"" seat\tgrey"\t4\n';
    expect(parseClipboardTable(text)).toEqual([
        ["Desk", "Oak top\nsteel legs", "2"],
        ["Chair", '12" seat\tgrey', "4"],
    ]);
});

test("a quote that does not close a cell is kept as typed", () => {
    const text = '"Pro" desk\t2\nChair\t"unclosed\nLamp\t1\n';
    expect(parseClipboardTable(text)).toEqual([
        ['"Pro" desk', "2"],
        ["Chair", '"unclosed'],
        ["Lamp", "1"],
    ]);
});

test("empty rows are dropped and rows padded to the same width", () => {
    const text = "Desk\t2\t\t\n\t\t\t\nChair\n";
    expect(parseClipboardTable(text)).toEqual([
        ["Desk", "2"],
        ["Chair", ""],
    ]);
});

test("only several cells are a table paste", () => {
    expect(isTablePaste("Desk\r\n", "<table><tr><td>Desk</td></tr></table>")).toBe(false);
    expect(isTablePaste("Desk\nChair\n", "<table><tr><td>Desk</td></tr></table>")).toBe(true);
    expect(isTablePaste("Desk\t2", "")).toBe(true);
    expect(isTablePaste("first line\nsecond line", "<p>first line</p>")).toBe(false);
    expect(isTablePaste("", "")).toBe(false);
});
