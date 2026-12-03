// Smart Import: products (with pictures), sales orders, purchase orders.
import { base } from "./env.mjs";
import { cogMenu, smartIdle, sleep } from "./helpers.mjs";
export { base, login, password } from "./env.mjs";

const UPDATE_FILE = "C:/Users/Asta/AppData/Local/Temp/claude/4237a743507ff3cb/751b06d0-a962-45e8-b369-90ea16c93393/scratchpad/product_price_update.xlsx";
const DEMO = "C:/Users/Asta/Desktop/sales/odoo-plugins/cux_smart_import/doc/demo_files/";

async function chooseFile(page, file) {
    file = file.includes(":") ? file : DEMO + file;
    await page.waitSel(".o_cux_si_dialog input[type=file]");
    await page.setFiles(".o_cux_si_dialog input[type=file]", [file]);
    await page.waitSel(".o_cux_si_dialog .o_cux_si_grid", 90000);
    await smartIdle(page);
}

async function apply(page) {
    await page.click(".o_cux_si_dialog .modal-footer .btn-primary", 1500);
    await smartIdle(page, 90000);
}

export const shots = [
    {
        module: "cux_smart_import_product", name: "si_product_01_preview", width: 1440, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/action-sale.product_template_action`, 2500);
            await cogMenu(page, "Smart Import");
            await chooseFile(page, "产品_01_产品目录_带图片.xlsx");
        },
    },
    {
        module: "cux_smart_import_product", name: "si_product_02_products", width: 1440, height: 900,
        async steps(page) {
            await apply(page);
            await page.goto(`${base}/odoo/action-sale.product_template_action`, 2500);
            await page.eval(`
                const input = document.querySelector(".o_searchview_input");
                input.focus();`);
            await page.type("DEMO-");
            await page.key("Enter", "Enter", 13);
            await sleep(2500);
        },
    },
    {
        module: "cux_smart_import_sale", name: "si_sale_01_preview", width: 1600, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/action-sale.action_quotations_with_onboarding`, 2500);
            await cogMenu(page, "Smart Import");
            await chooseFile(page, "销售_08_Customer_PO_English.pdf");
            await page.waitFor(`!document.querySelector(".o_cux_si_original_toggle").disabled`, 30000);
            await page.click(".o_cux_si_original_toggle", 3000);
        },
    },
    {
        module: "cux_smart_import_sale", name: "si_sale_02_order", width: 1600, height: 900,
        async steps(page) {
            await apply(page);
            await page.click(".o_cux_si_dialog .modal-footer .btn-primary", 3000);
            await page.waitSel(".o_form_view .o_field_x2many_list");
            await sleep(1500);
        },
    },
    {
        module: "cux_smart_import_purchase", name: "si_purchase_01_preview", width: 1600, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/action-purchase.purchase_rfq`, 2500);
            await cogMenu(page, "Smart Import");
            await chooseFile(page, "采购_10_供应商报价单.pdf");
            await page.waitFor(`!document.querySelector(".o_cux_si_original_toggle").disabled`, 30000);
            await page.click(".o_cux_si_original_toggle", 3000);
        },
    },
    {
        module: "cux_smart_import_purchase", name: "si_purchase_02_order", width: 1600, height: 900,
        async steps(page) {
            await apply(page);
            await page.click(".o_cux_si_dialog .modal-footer .btn-primary", 3000);
            await page.waitSel(".o_form_view .o_field_x2many_list");
            await sleep(1500);
        },
    },
    {
        module: "cux_smart_import_product_update", name: "si_update_01_preview", width: 1440, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/action-sale.product_template_action`, 2500);
            await cogMenu(page, "Smart Import");
            await page.waitSel("#o_cux_si_mode");
            await page.eval(`const s = document.querySelector("#o_cux_si_mode");
                s.value = "update"; s.dispatchEvent(new Event("change", {bubbles: true}));`);
            await sleep(800);
            await chooseFile(page, UPDATE_FILE);
        },
    },
    {
        module: "cux_smart_import_product_update", name: "si_update_02_result", width: 1440, height: 900,
        async steps(page) {
            await apply(page);
        },
    },
];
