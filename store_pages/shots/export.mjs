// Export with Pictures: the export dialog, then the file (downloaded for the next shot).
import { mkdirSync, writeFileSync } from "node:fs";
import { base } from "./env.mjs";
import { cogMenu, sleep } from "./helpers.mjs";
export { base, login, password } from "./env.mjs";

const DOWNLOADS = process.env.CUX_DOWNLOADS || "C:/Users/Asta/AppData/Local/Temp/claude/4237a743507ff3cb/751b06d0-a962-45e8-b369-90ea16c93393/scratchpad/downloads";

export const shots = [
    {
        module: "cux_export_images", name: "export_01_dialog", width: 1440, height: 900,
        async steps(page) {
            await page.goto(`${base}/odoo/action-sale.product_template_action?view_type=list`, 2500);
            await page.eval(`document.querySelector(".o_searchview_input").focus();`);
            await page.type("FURN_");
            await page.key("Enter", "Enter", 13);
            await sleep(2000);
            await page.click("thead .o_list_record_selector input", 1000);
            await cogMenu(page, "Export");
            await page.waitSel(".o_export_data_dialog .o_export_tree_item");
            // keep only the fields of a catalog, in this order
            await page.eval(`for (const b of document.querySelectorAll(".o_export_data_dialog .o_right_field_panel .o_remove_field, .o_export_data_dialog [title='Remove field']")) b.click();`);
            await sleep(600);
            for (const field of ["default_code", "name", "image_1920", "list_price", "barcode"]) {
                await page.eval(`document.querySelector('.o_export_data_dialog .o_export_tree_item[data-field_id="${field}"] .o_add_field').click();`);
                await sleep(400);
            }
            await sleep(800);
        },
    },
    {
        // not a picture: the export itself, written to DOWNLOADS for export_02_result
        module: "cux_export_images", name: "export_download", width: 1440, height: 900,
        async steps(page) {
            const res = await page.eval(`
                const data = {model: "product.template", ids: false, domain: [["default_code", "like", "FURN_"], ["image_1920", "!=", false]],
                    fields: [{name: "default_code", label: "Internal Reference", type: "char"}, {name: "name", label: "Name", type: "char"},
                             {name: "image_1920", label: "Image", type: "binary"}, {name: "list_price", label: "Sales Price", type: "float"},
                             {name: "barcode", label: "Barcode", type: "char"}],
                    groupby: [], context: {lang: "en_US"}, import_compat: false};
                const fd = new FormData();
                fd.append("data", JSON.stringify(data));
                fd.append("csrf_token", odoo.csrf_token);
                const r = await fetch("/web/export/xlsx", {method: "POST", body: fd});
                const bytes = new Uint8Array(await r.arrayBuffer());
                let bin = "";
                for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
                return {status: r.status, type: r.headers.get("content-type"), b64: btoa(bin)};`);
            mkdirSync(DOWNLOADS, { recursive: true });
            writeFileSync(`${DOWNLOADS}/product_export.xlsx`, Buffer.from(res.b64, "base64"));
            console.log("export", res.status, res.type, res.b64.length);
            return { x: 0, y: 0, width: 10, height: 10 };
        },
    },
];
