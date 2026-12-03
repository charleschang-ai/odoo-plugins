// Screenshots of a running Odoo for the Apps Store pages, through the Chrome
// DevTools Protocol (Node 22+, no package needed).
//
//   node shoot.mjs <scenario.mjs> [shot-name,shot-name...]
//
// A scenario module exports `base` (Odoo URL), `login`, `password` and
// `shots`: a list of {name, width, height, steps: async (page) => {...}, clip}.
// Pictures are written to <module>/static/description/assets/screenshots/.

import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { tmpdir } from "node:os";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "..");
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const PORT = 9333;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class Page {
    constructor(ws) {
        this.ws = ws;
        this.id = 0;
        this.pending = new Map();
        this.listeners = [];
        ws.onmessage = (event) => {
            const msg = JSON.parse(event.data);
            if (msg.id && this.pending.has(msg.id)) {
                const { resolve, reject } = this.pending.get(msg.id);
                this.pending.delete(msg.id);
                msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result);
            } else if (msg.method) {
                for (const l of this.listeners) l(msg);
            }
        };
    }
    send(method, params = {}) {
        const id = ++this.id;
        this.ws.send(JSON.stringify({ id, method, params }));
        return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
    }
    async eval(expression) {
        const res = await this.send("Runtime.evaluate", {
            expression: `(async () => { ${expression} })()`,
            awaitPromise: true,
            returnByValue: true,
        });
        if (res.exceptionDetails) {
            throw new Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
        }
        return res.result.value;
    }
    async goto(url, settle = 1500) {
        await this.send("Page.navigate", { url });
        await this.waitFor("document.readyState === 'complete'", 30000);
        await sleep(settle);
    }
    async waitFor(condition, timeout = 15000) {
        const end = Date.now() + timeout;
        while (Date.now() < end) {
            try {
                if (await this.eval(`return Boolean(${condition});`)) return;
            } catch {
                // page navigating
            }
            await sleep(200);
        }
        throw new Error(`timeout waiting for ${condition}`);
    }
    async waitSel(selector, timeout = 15000) {
        await this.waitFor(`document.querySelector(${JSON.stringify(selector)})`, timeout);
    }
    async click(selector, settle = 800) {
        await this.waitSel(selector);
        const box = await this.eval(`
            const el = document.querySelector(${JSON.stringify(selector)});
            el.scrollIntoView({block: "center"});
            const r = el.getBoundingClientRect();
            return {x: r.x + r.width / 2, y: r.y + r.height / 2};`);
        for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) {
            await this.send("Input.dispatchMouseEvent", {
                type, x: box.x, y: box.y, button: "left", clickCount: 1,
            });
        }
        await sleep(settle);
    }
    async clickText(selector, text, settle = 800) {
        const sel = `[...document.querySelectorAll(${JSON.stringify(selector)})].find(e => e.textContent.trim().includes(${JSON.stringify(text)}))`;
        await this.waitFor(sel);
        const box = await this.eval(`
            const el = ${sel};
            el.scrollIntoView({block: "center"});
            const r = el.getBoundingClientRect();
            return {x: r.x + r.width / 2, y: r.y + r.height / 2};`);
        for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) {
            await this.send("Input.dispatchMouseEvent", {
                type, x: box.x, y: box.y, button: "left", clickCount: 1,
            });
        }
        await sleep(settle);
    }
    async drag(from, to, settle = 500) {
        await this.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: from.x, y: from.y });
        await this.send("Input.dispatchMouseEvent", { type: "mousePressed", x: from.x, y: from.y, button: "left", clickCount: 1 });
        const steps = 12;
        for (let i = 1; i <= steps; i++) {
            await this.send("Input.dispatchMouseEvent", {
                type: "mouseMoved", button: "left", buttons: 1,
                x: from.x + ((to.x - from.x) * i) / steps,
                y: from.y + ((to.y - from.y) * i) / steps,
            });
            await sleep(30);
        }
        await this.send("Input.dispatchMouseEvent", { type: "mouseReleased", x: to.x, y: to.y, button: "left", clickCount: 1 });
        await sleep(settle);
    }
    async type(text) {
        await this.send("Input.insertText", { text });
    }
    async key(key, code = key, keyCode = 0) {
        await this.send("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode });
        await this.send("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode });
    }
    async setFiles(selector, files) {
        const { root } = await this.send("DOM.getDocument", { depth: -1, pierce: true });
        const { nodeId } = await this.send("DOM.querySelector", { nodeId: root.nodeId, selector });
        await this.send("DOM.setFileInputFiles", { nodeId, files: files.map((f) => resolve(f)) });
    }
    async size(width, height) {
        await this.send("Emulation.setDeviceMetricsOverride", {
            width, height, deviceScaleFactor: 1, mobile: false,
        });
    }
    async shot(path, clip) {
        const params = { format: "png" };
        if (clip) params.clip = { ...clip, scale: 1 };
        const { data } = await this.send("Page.captureScreenshot", params);
        mkdirSync(dirname(path), { recursive: true });
        writeFileSync(path, Buffer.from(data, "base64"));
        console.log("wrote", path);
    }
}

async function main() {
    const [scenarioPath, only] = process.argv.slice(2);
    const scenario = await import(pathToFileURL(resolve(scenarioPath)).href);
    const profile = join(tmpdir(), `cux-shoot-${process.pid}`);
    const chrome = spawn(CHROME, [
        "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
        "--no-first-run", "--no-default-browser-check", "--hide-scrollbars",
        "--force-device-scale-factor=1", "--lang=en-US", "--window-size=1440,900",
    ], { stdio: "ignore" });
    try {
        let target;
        for (let i = 0; i < 50 && !target; i++) {
            try {
                const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
                target = list.find((t) => t.type === "page");
            } catch {
                await sleep(200);
            }
        }
        const ws = new WebSocket(target.webSocketDebuggerUrl);
        await new Promise((r) => (ws.onopen = r));
        const page = new Page(ws);
        await page.send("Page.enable");
        await page.send("Runtime.enable");
        await page.send("DOM.enable");
        await page.size(1440, 900);

        // Log in once (local demo database, its demo credentials).
        await page.goto(`${scenario.base}/web/login`);
        await page.eval(`
            document.querySelector("input[name=login]").value = ${JSON.stringify(scenario.login)};
            document.querySelector("input[name=password]").value = ${JSON.stringify(scenario.password)};
            document.querySelector("form").submit();`);
        await sleep(2500);
        try {
            await page.waitFor("document.querySelector('.o_main_navbar')", 60000);
        } catch (e) {
            await page.shot(join(tmpdir(), "cux-failed-login.png"));
            throw e;
        }

        for (const shot of scenario.shots) {
            if (only && !only.split(",").includes(shot.name)) continue;
            await page.size(shot.width || 1440, shot.height || 900);
            try {
                const clip = await shot.steps(page, { sleep, REPO });
                const out = join(REPO, shot.module, "static/description/assets/screenshots", `${shot.name}.png`);
                await page.shot(out, clip || shot.clip);
            } catch (e) {
                console.error(`FAILED ${shot.name}: ${e.message}`);
                await page.shot(join(tmpdir(), `cux-failed-${shot.name}.png`));
            }
        }
        ws.close();
    } finally {
        chrome.kill();
        await sleep(500);
        try {
            rmSync(profile, { recursive: true, force: true });
        } catch {
            // Chrome may still hold the profile
        }
    }
}

main().catch((e) => {
    console.error(e);
    process.exit(1);
});
