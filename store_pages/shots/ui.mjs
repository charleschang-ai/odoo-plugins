// Chatter Panel and Sticky List Header.
export { base, login, password } from "./env.mjs";

const LONG_SO = 23; // quotation with 38 lines (setup script)
const FILES_SO = 24; // quotation with a Word and an Excel attachment

export const shots = [
    {
        module: "cux_web_list_ux", name: "list_01_sticky", width: 1440, height: 900,
        async steps(page, { base }) {
            await page.goto(`${process.env.ODOO_URL || "http://127.0.0.1:8079"}/odoo/sales/${LONG_SO}`, 2500);
            await page.waitSel(".o_field_x2many_list .o_list_renderer tbody tr.o_data_row");
            const info = await page.eval(`
                const r = document.querySelector(".o_field_x2many_list .o_list_renderer");
                const nb = document.querySelector(".o_notebook");
                let c = nb.parentElement;
                while (c && c.scrollHeight <= c.clientHeight + 2) c = c.parentElement;
                c.scrollTop += nb.getBoundingClientRect().top - 160;
                r.scrollTop = 520;
                return {scrollable: r.scrollHeight > r.clientHeight, top: r.scrollTop, h: r.clientHeight,
                        container: c.className};`);
            console.log(JSON.stringify(info));
            await new Promise((r) => setTimeout(r, 600));
        },
    },
    {
        module: "web_chatter_panel", name: "chatter_01_panel", width: 1600, height: 900,
        async steps(page) {
            await page.eval(`localStorage.removeItem("web_chatter_panel.collapsed"); localStorage.removeItem("web_chatter_panel.width");`);
            await page.goto(`${process.env.ODOO_URL || "http://127.0.0.1:8079"}/odoo/sales/${FILES_SO}`, 2500);
            await page.waitSel(".asta_chatter_toggle");
        },
    },
    {
        module: "web_chatter_panel", name: "chatter_02_collapsed", width: 1600, height: 900,
        async steps(page) {
            await page.click(".asta_chatter_toggle", 1200);
            await page.waitSel(".asta_chatter_expand_btn");
        },
    },
];
