// Paste from Excel: lines of a new quotation, and the products list.
import { base } from "./env.mjs";
import { sleep } from "./helpers.mjs";
export { base, login, password } from "./env.mjs";

const LINES = [
    ["Item No.", "Description", "Q'ty", "Unit Price", "Amount"],
    ["FURN_0269", "Office chair, black", "12", "118.00", "1,416.00"],
    ["E-COM06", "Corner desk right", "6", "147.00", "882.00"],
    ["FURN_0001", "Desk organizer", "25", "5.10", "127.50"],
    ["FURN_0006", "Monitor stand", "25", "3.19", "79.75"],
    ["E-COM11", "Cabinet with doors", "4", "140.00", "560.00"],
    ["FR-220", "Ergonomic footrest", "10", "35.00", "350.00"],
    ["", "Total", "", "", "3,415.25"],
];
const PRODUCTS = [
    ["Name", "Internal Reference", "Barcode", "Sales Price", "Cost", "Product Type"],
    ["Bamboo desk tray", "BT-120", "6923450601120", "12.50", "5.20", "Goods"],
    ["Cable organizer box", "CB-310", "6923450601311", "18.90", "7.80", "Goods"],
    ["LED desk lamp", "LP-045", "6923450600451", "39.00", "16.40", "Goods"],
    ["Ergonomic footrest", "FR-220", "6923450602205", "35.00", "14.00", "Goods"],
    ["Whiteboard 90x60", "WB-906", "6923450609066", "49.00", "21.00", "Goods"],
];
const tsv = (rows) => rows.map((r) => r.join("\t")).join("\r\n") + "\r\n";

async function paste(page, selector, rows) {
    await page.eval(`
        const dt = new DataTransfer();
        dt.setData("text/plain", ${JSON.stringify(tsv(rows))});
        const target = ${selector ? `document.querySelector(${JSON.stringify(selector)})` : "document.body"};
        target.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));`);
    await page.waitSel(".modal .modal-footer .btn-primary", 20000);
    await sleep(800);
    await page.waitFor(`!document.querySelector(".modal .spinner-border")`, 30000);
    await sleep(1200);
}

export const shots = [
    {
        module: "cux_excel_paste", name: "paste_01_dialog", width: 1440, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/sales/new`, 2500);
            await page.click(".o_field_widget[name=partner_id] input", 500);
            await page.type("Deco Addict");
            await page.waitSel(".o-autocomplete--dropdown-item");
            await sleep(800);
            await page.click(".o-autocomplete--dropdown-item", 1500);
            await paste(page, ".o_field_x2many_list .o_list_renderer", LINES);
        },
    },
    {
        module: "cux_excel_paste", name: "paste_02_problems", width: 1440, height: 900,
        async steps(page) {
            await page.clickText(".modal button", "Show them", 1200);
        },
    },
    {
        module: "cux_excel_paste", name: "paste_03_lines", width: 1440, height: 900,
        async steps(page) {
            await page.click(".modal .o_cux_paste_skip_problems", 1200);
            await page.click(".modal .modal-footer .btn-primary", 2500);
            await page.waitFor(`!document.querySelector(".modal")`, 30000);
            await sleep(1500);
            await page.eval(`document.querySelector(".o_notebook").scrollIntoView({block: "start"});`);
            await sleep(800);
        },
    },
    {
        module: "cux_excel_paste", name: "paste_04_records", width: 1440, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/action-sale.product_template_action?view_type=list`, 2500);
            await page.waitSel(".o_list_renderer .o_data_row");
            await page.eval(`document.activeElement && document.activeElement.blur();`);
            await paste(page, "", PRODUCTS);
        },
    },
];
