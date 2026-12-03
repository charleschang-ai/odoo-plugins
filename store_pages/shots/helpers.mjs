export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Opens the gear menu of the control panel and picks an item by its label. */
export async function cogMenu(page, label) {
    await page.waitFor(`document.querySelector(".o_control_panel_breadcrumbs_actions button, .o_cp_action_menus button")`);
    const box = await page.eval(`
        const b = document.querySelector(".o_control_panel_breadcrumbs_actions button, .o_cp_action_menus button");
        const r = b.getBoundingClientRect();
        return {x: r.x + r.width / 2, y: r.y + r.height / 2};`);
    for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) {
        await page.send("Input.dispatchMouseEvent", { type, x: box.x, y: box.y, button: "left", clickCount: 1 });
    }
    await sleep(600);
    await page.clickText(".o-dropdown-item, .dropdown-item", label, 1500);
}

/** Waits until the Smart Import dialog has finished reading and matching. */
export async function smartIdle(page, timeout = 60000) {
    await sleep(800);
    await page.waitFor(`!document.querySelector(".o_cux_si_dialog .spinner-border")`, timeout);
    await sleep(800);
}
