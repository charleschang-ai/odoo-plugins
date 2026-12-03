// Word Preview and Online Spreadsheet, from the attachments of a quotation.
import { base } from "./env.mjs";
export { base, login, password } from "./env.mjs";

const FILES_SO = 24; // quotation with a Word and an Excel attachment (setup script)

async function hoverCard(page, name) {
    const box = await page.eval(`
        const card = [...document.querySelectorAll(".o-mail-AttachmentContainer, .o-mail-AttachmentCard, .o-mail-AttachmentImage")]
            .find((e) => e.textContent.includes(${JSON.stringify(name)}) || (e.title || "").includes(${JSON.stringify(name)}));
        const r = card.getBoundingClientRect();
        return {x: r.x + r.width / 2, y: r.y + r.height / 3};`);
    await page.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: box.x, y: box.y });
    await new Promise((r) => setTimeout(r, 600));
    return box;
}

async function openSheet(page, name) {
    const box = await hoverCard(page, name);
    for (const type of ["mousePressed", "mouseReleased"]) {
        await page.send("Input.dispatchMouseEvent", { type, x: box.x, y: box.y, button: "left", clickCount: 1 });
    }
    await page.waitSel(".o_cux_spreadsheet_action .o-spreadsheet", 60000);
    await new Promise((r) => setTimeout(r, 2500));
}

async function openOrder(page) {
    await page.goto(`${base}/odoo/sales/${FILES_SO}`, 2500);
    await page.waitSel(".o-cux-Attachment-previewWord, .o-mail-AttachmentContainer, .o-mail-AttachmentCard");
}

export const shots = [
    {
        module: "cux_doc_preview", name: "word_01_chatter", width: 1600, height: 900,
        async steps(page) {
            await page.eval(`localStorage.removeItem("web_chatter_panel.collapsed");`);
            await openOrder(page);
            await hoverCard(page, "Product catalog.docx");
        },
    },
    {
        module: "cux_doc_preview", name: "word_02_preview", width: 1440, height: 900,
        async steps(page) {
            await openOrder(page);
            await page.click(".o-cux-Attachment-previewWord", 1500);
            await page.waitSel(".o_cux_word_preview");
            await page.waitFor(`(() => { const f = document.querySelector(".o_cux_word_frame:not(.d-none)");
                return f && f.contentDocument && f.contentDocument.body && f.contentDocument.body.innerText.length > 20; })()`, 30000);
            await new Promise((r) => setTimeout(r, 1500));
        },
    },
    {
        module: "cux_spreadsheet", name: "sheet_01_chatter", width: 1600, height: 900,
        async steps(page) {
            await openOrder(page);
            await hoverCard(page, "Quotation 2027.xlsx");
        },
    },
    {
        module: "cux_spreadsheet", name: "sheet_02_editor", width: 1440, height: 900,
        async steps(page) {
            await openOrder(page);
            // the WPS list first, so that it is listed too; then the catalog with pictures
            for (const name of ["Goods list (WPS pictures).xlsx", "Product catalog with pictures.xlsx"]) {
                await openSheet(page, name);
                await page.click(".o_cux_spreadsheet_back", 2500);
                await page.waitSel(".o-mail-AttachmentContainer, .o-mail-AttachmentCard");
            }
            await openSheet(page, "Quotation 2027.xlsx");
            await new Promise((r) => setTimeout(r, 2500));
            await page.eval(`const b = [...document.querySelectorAll(".o_cux_spreadsheet_notes button")].find(e => e.textContent.includes("Got It")); if (b) b.click();`);
            await new Promise((r) => setTimeout(r, 800));
        },
    },
    {
        module: "cux_spreadsheet", name: "sheet_03_versions", width: 1440, height: 900,
        async steps(page) {
            await page.click(".o_cux_spreadsheet_versions", 2000);
            await page.waitSel(".modal");
            await new Promise((r) => setTimeout(r, 1000));
        },
    },
    {
        module: "cux_spreadsheet", name: "sheet_04_list", width: 1440, height: 900,
        async steps(page) {
            await page.click(".o_cux_spreadsheet_back", 2500);
            await page.goto(`${base}/odoo/action-cux_spreadsheet.cux_spreadsheet_action_list`, 3000);
            await page.waitSel(".o_kanban_record, .o_data_row");
            await new Promise((r) => setTimeout(r, 1500));
        },
    },
    {
        module: "cux_export_images", name: "export_02_result", width: 1440, height: 900,
        async steps(page) {
            await openOrder(page);
            await openSheet(page, "Product catalog export.xlsx");
            await page.eval(`const b = [...document.querySelectorAll(".o_cux_spreadsheet_notes button")].find(e => e.textContent.includes("Got It")); if (b) b.click();`);
            await new Promise((r) => setTimeout(r, 1000));
        },
    },
];
