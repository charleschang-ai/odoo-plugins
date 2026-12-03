import { Component, onMounted, proxy, signal, useProps } from "@odoo/owl";
import { loadJS } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

// not "static/lib": the repository .gitignore ignores every lib/ folder
const LIB = "/cux_doc_preview/static/vendor";
const SAFE_LINK = /^(https?:|mailto:|#)/i;
// the frame never loads anything from outside: pictures are inlined (data:)
const CSP = "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; font-src data: blob:";
const PICTURE = "￼";
const FRAME_STYLE = `
    html, body { margin: 0; background: #e9ecef; }
    .docx-wrapper { background: #e9ecef !important; padding: 24px !important; }
    .docx-wrapper > section.docx { box-shadow: 0 1px 4px rgba(0, 0, 0, 0.25) !important; margin-bottom: 24px !important; }
    .o_page {
        box-sizing: border-box; max-width: 21cm; min-height: 29.7cm; margin: 24px auto; padding: 2cm 2.2cm;
        background: #fff; color: #000; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.25);
        font: 14px/1.6 "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "SimSun", sans-serif;
    }
    .o_page p { margin: 0 0 0.3em; min-height: 1.6em; white-space: pre-wrap; overflow-wrap: anywhere; }
    .o_page h1, .o_page h2, .o_page h3, .o_page h4, .o_page h5, .o_page h6 { margin: 0.6em 0 0.3em; white-space: pre-wrap; }
    .o_page table { border-collapse: collapse; width: 100%; margin: 0.4em 0 0.8em; }
    .o_page td { border: 1px solid #999; padding: 4px 6px; vertical-align: top; white-space: pre-wrap; overflow-wrap: anywhere; }
    .o_page hr.o_page_break { border: 0; border-top: 1px dashed #adb5bd; margin: 1.5em -2.2cm; }
    .o_page .o_picture { display: inline-block; padding: 0 4px; border: 1px dashed #adb5bd; color: #6c757d; font-size: 12px; }
    .o_page .o_truncated { color: #6c757d; font-style: italic; }
    .o_html_page { min-height: 0; }
`;

/**
 * Read-only preview of a Word attachment (.doc, .docx, .wps; action param
 * ``attachment_id``). The server tells what to show (``ir.attachment.cux_word_preview``):
 *
 * * docx: drawn by docx-preview in the browser ("quick view"); "Page view"
 *   asks the server for a PDF when LibreOffice is installed there;
 * * pdf: the PDF made by LibreOffice, in the PDF viewer of Odoo;
 * * html: a web page saved as .doc, cleaned by the server;
 * * text: the text of a .doc file, when the server has no LibreOffice.
 *
 * Documents are shown in a sandboxed iframe without scripts and with a content
 * security policy that loads nothing from outside: neither their styles nor
 * their content can reach the Odoo page. Embedded HTML parts of .docx files
 * (altChunk) are not rendered and links other than http(s), mailto and
 * anchors are removed.
 */
export class CuxWordPreview extends Component {
    static template = "cux_doc_preview.WordPreview";
    static components = { ControlPanel };
    static path = "cux-word-preview";
    static displayName = _t("Word Preview");

    props = useProps(standardActionServiceProps);
    frameRef = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.attachmentId = this.props.action.params?.attachment_id;
        this.state = proxy({
            status: "loading",
            error: "",
            view: "",
            kind: "",
            notice: "",
            canPdf: false,
            pdfUrl: "",
        });
        onMounted(() => this.load());
    }

    get frameVisible() {
        return this.state.status !== "error" && ["docx", "html", "text"].includes(this.state.view);
    }

    /**
     * @param {"pdf"} [mode]
     */
    async load(mode) {
        this.state.status = "loading";
        this.state.error = "";
        try {
            if (!this.name) {
                const [attachment] = await this.orm.read("ir.attachment", [this.attachmentId], ["name"]);
                this.name = attachment.name;
                this.env.config?.setDisplayName?.(attachment.name);
                this.props.updateActionState?.({ attachment_id: this.attachmentId });
            }
            const info = await this.orm.call("ir.attachment", "cux_word_preview", [[this.attachmentId]], {
                mode: mode || false,
            });
            if (info.type === "error" && mode === "pdf" && this.state.view === "docx") {
                // the quick view stays: it is already drawn in the frame
                this.notification.add(info.message, { type: "warning" });
                this.state.canPdf = false;
                this.state.status = "ready";
                return;
            }
            this.state.kind = info.kind;
            this.state.canPdf = Boolean(info.can_pdf);
            this.state.notice = info.notice || "";
            if (info.type === "error") {
                throw new Error(info.message);
            }
            this.state.view = info.type;
            if (info.type === "pdf") {
                this.state.pdfUrl = `/web/static/lib/pdfjs/web/viewer.html?file=${encodeURIComponent(
                    info.url
                )}#pagemode=none`;
            } else if (info.type === "docx") {
                await this.renderDocx();
            } else if (info.type === "html") {
                this.renderHtml(info.head, info.body);
            } else if (info.type === "text") {
                this.renderText(info.blocks, info.truncated);
            }
            this.state.status = "ready";
        } catch (error) {
            this.state.status = "error";
            this.state.error =
                error.data?.message ||
                error.message ||
                _t("This document could not be shown: download it to open it.");
        }
    }

    /**
     * Start a new document in the frame.
     *
     * @param {string} head trusted markup for the head (styles)
     * @param {string} body markup for the body
     * @returns {Document}
     */
    writeFrame(head, body) {
        const doc = this.frameRef().contentDocument;
        doc.open();
        doc.write(
            `<!DOCTYPE html><html><head><meta charset="utf-8">` +
                `<meta http-equiv="Content-Security-Policy" content="${CSP}">` +
                `<style>${FRAME_STYLE}</style>${head}</head><body>${body}</body></html>`
        );
        doc.close();
        return doc;
    }

    async renderDocx() {
        await loadJS(`${LIB}/jszip/jszip.min.js`);
        await loadJS(`${LIB}/docx_preview/docx-preview.min.js`);
        const response = await fetch(`/web/content/${this.attachmentId}`);
        if (!response.ok) {
            throw new Error(_t("The file could not be read (%(status)s).", { status: response.status }));
        }
        const content = await response.blob();
        // docx-preview empties the containers it is given: keep our style apart
        const doc = this.writeFrame("", `<div class="o_docx_styles"></div><div class="o_docx_body"></div>`);
        await window.docx.renderAsync(content, doc.querySelector(".o_docx_body"), doc.querySelector(".o_docx_styles"), {
            className: "docx",
            inWrapper: true,
            breakPages: true,
            ignoreLastRenderedPageBreak: true,
            renderHeaders: true,
            renderFooters: true,
            renderFootnotes: true,
            renderEndnotes: true,
            renderAltChunks: false,
            useBase64URL: true,
        });
        this.fixLinks(doc);
    }

    /**
     * @param {string} head style elements of the page (cleaned by the server)
     * @param {string} body content of the page (cleaned by the server)
     */
    renderHtml(head, body) {
        const doc = this.writeFrame(head || "", `<div class="o_page o_html_page">${body || ""}</div>`);
        this.fixLinks(doc);
    }

    /**
     * @param {Object[]} blocks paragraphs, tables and page breaks
     * @param {boolean} truncated
     */
    renderText(blocks, truncated) {
        const doc = this.writeFrame("", `<div class="o_page"></div>`);
        const page = doc.querySelector(".o_page");
        for (const block of blocks) {
            if (block.type === "page_break") {
                const rule = doc.createElement("hr");
                rule.className = "o_page_break";
                page.append(rule);
            } else if (block.type === "table") {
                const table = doc.createElement("table");
                const tbody = doc.createElement("tbody");
                for (const cells of block.rows) {
                    const row = doc.createElement("tr");
                    for (const cell of cells) {
                        const td = doc.createElement("td");
                        this.appendText(doc, td, cell);
                        row.append(td);
                    }
                    tbody.append(row);
                }
                table.append(tbody);
                page.append(table);
            } else {
                const level = Math.min(block.heading || 0, 6);
                const paragraph = doc.createElement(level ? `h${level}` : "p");
                if (block.align) {
                    paragraph.style.textAlign = block.align;
                }
                this.appendText(doc, paragraph, block.text);
                page.append(paragraph);
            }
        }
        if (truncated) {
            const more = doc.createElement("p");
            more.className = "o_truncated";
            more.textContent = _t("The document is longer: download it to read the rest.");
            page.append(more);
        }
    }

    /**
     * Add text to an element, pictures shown as a "[picture]" mark.
     */
    appendText(doc, element, text) {
        const parts = (text || "").split(PICTURE);
        parts.forEach((part, index) => {
            if (index) {
                const mark = doc.createElement("span");
                mark.className = "o_picture";
                mark.textContent = _t("[picture]");
                element.append(mark);
            }
            if (part) {
                element.append(doc.createTextNode(part));
            }
        });
    }

    /**
     * Links open in a new tab; links of other schemes are removed.
     */
    fixLinks(doc) {
        for (const link of doc.querySelectorAll("a[href]")) {
            const href = link.getAttribute("href");
            if (!SAFE_LINK.test(href)) {
                link.removeAttribute("href");
            } else if (!href.startsWith("#")) {
                link.setAttribute("target", "_blank");
                link.setAttribute("rel", "noopener noreferrer");
            }
        }
    }

    showPageView() {
        return this.load("pdf");
    }

    showQuickView() {
        return this.load();
    }

    download() {
        return download({
            url: `/web/content/${this.attachmentId}`,
            data: { download: "true" },
        });
    }
}

registry.category("actions").add("cux_word_preview", CuxWordPreview);
