import { Model } from "@odoo/o-spreadsheet";
import { Component, markRaw, onWillStart, onWillUnmount, proxy, signal, useProps } from "@odoo/owl";
import { SpreadsheetComponent } from "@spreadsheet/actions/spreadsheet_component";
import { createDefaultCurrency } from "@spreadsheet/currency/helpers";
import { OdooDataProvider } from "@spreadsheet/data_sources/odoo_data_provider";
import { cookie } from "@web/core/browser/cookie";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { useSetupAction } from "@web/search/action_hook";
import { Breadcrumbs } from "@web/search/breadcrumbs/breadcrumbs";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { CuxSpreadsheetFileStore } from "./file_store";
import { explainImportWarnings } from "./import_notes";
import { insertOdooData } from "./insert_odoo_data";
import { makeThumbnail } from "./thumbnail";
import { CuxBusTransport } from "./transport";
import { CuxVersionsDialog } from "./versions_dialog";

// a snapshot (the whole content saved at once) is taken this often while editing
const SNAPSHOT_DELAY = 5 * 60 * 1000;

/**
 * Online editor of a cux.spreadsheet (action param ``spreadsheet_id``), or
 * read-only view of a version (``version_id``) or of an xlsx attachment
 * (``attachment_id``).
 *
 * Everybody who may modify the document edits at the same time: every change
 * is sent to the server at once and comes to the other editors through the
 * bus (see CuxBusTransport); the others see it live, read-only.
 */
export class CuxSpreadsheetAction extends Component {
    static template = "cux_spreadsheet.SpreadsheetAction";
    static components = { Breadcrumbs, ControlPanel, Dropdown, DropdownItem, SpreadsheetComponent };
    static path = "cux-spreadsheet";
    static displayName = _t("Online Spreadsheet");

    props = useProps(standardActionServiceProps);
    rootRef = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.ui = useService("ui");
        // The breadcrumbs are drawn by this action, next to "Back", ending
        // with the name of the spreadsheet (editable), instead of after the
        // buttons by the control panel (as a view does, through its config).
        this.breadcrumbs = proxy(this.env.config?.breadcrumbs || []);
        if (this.env.config) {
            this.env.config.noBreadcrumbs = true;
        }
        const params = this.props.action.params || {};
        this.spreadsheetId = params.spreadsheet_id;
        this.attachmentId = params.attachment_id;
        this.versionId = params.version_id;
        this.insertion = params.insert_odoo_data;
        this.transport = null;
        this.left = false;
        this.reloading = false;
        this.changedSinceThumbnail = false;
        this.state = proxy({
            status: "loading", // loading, ready, error
            error: "",
            name: "",
            readonly: true,
            canEdit: false,
            isPreview: false,
            isVersion: false,
            canRestore: false,
            canReplaceSource: false,
            sourceAttachment: false,
            resModel: false,
            resId: false,
            resName: "",
            notes: [],
            showNotes: false,
            synchronized: true,
            others: [],
            busy: false,
        });

        onWillStart(() => this.load());
        useSetupAction({
            beforeLeave: () => this.leave(),
            beforeUnload: () => this.leave(),
        });
        onWillUnmount(() => this.leave());
    }

    // ------------------------------------------------------------------
    // Loading
    // ------------------------------------------------------------------

    async load() {
        let session;
        try {
            if (this.versionId) {
                session = await this.orm.call("cux.spreadsheet.version", "get_preview", [
                    [this.versionId],
                ]);
                this.spreadsheetId = session.spreadsheet_id;
                this.props.updateActionState?.({ version_id: this.versionId });
            } else if (this.spreadsheetId) {
                session = await this.orm.call("cux.spreadsheet", "join_session", [
                    [this.spreadsheetId],
                ]);
                this.props.updateActionState?.({ spreadsheet_id: this.spreadsheetId });
            } else {
                session = await this.orm.call("cux.spreadsheet", "get_attachment_preview", [
                    this.attachmentId,
                ]);
                this.props.updateActionState?.({ attachment_id: this.attachmentId });
            }
        } catch (error) {
            this.state.status = "error";
            this.state.error = error.data?.message || error.message || String(error);
            return;
        }
        Object.assign(this.state, {
            name: session.name,
            readonly: session.readonly,
            canEdit: Boolean(session.can_edit),
            isPreview: Boolean(session.is_preview),
            isVersion: Boolean(session.is_version),
            canRestore: Boolean(session.can_restore),
            canReplaceSource: Boolean(session.can_replace_source),
            sourceAttachment: session.source_attachment || false,
            resModel: session.res_model || false,
            resId: session.res_id || false,
            resName: session.res_name || "",
        });
        this.env.config?.setDisplayName?.(session.name);
        const importNotes = [];
        this.model = this.createModel(session, importNotes);
        const notes = [...(session.notes || []), ...importNotes];
        this.state.notes = notes;
        this.state.showNotes = Boolean(session.is_xlsx_data && notes.length && !this.state.isVersion);
        if (this.isCollaborative && !this.state.readonly) {
            if (importNotes.length) {
                this.orm.silent.call("cux.spreadsheet", "add_import_notes", [[this.spreadsheetId], importNotes]);
            }
            this.snapshotInterval = setInterval(() => this.snapshot(), SNAPSHOT_DELAY);
            if (this.insertion) {
                // once only: not again when coming back to this editor (breadcrumbs)
                delete this.props.action.params.insert_odoo_data;
                await insertOdooData(this.env, this.model, this.insertion);
            }
        }
        this.state.status = "ready";
    }

    get isCollaborative() {
        return Boolean(this.spreadsheetId && !this.state.isVersion && !this.state.isPreview);
    }

    createModel(session, importNotes) {
        const odooDataProvider = new OdooDataProvider(this.env);
        const geoJsonService = this.env.services.geo_json_service;
        const config = {
            custom: { env: this.env, orm: this.orm, odooDataProvider },
            mode: session.readonly ? "readonly" : "normal",
            defaultCurrency: createDefaultCurrency(session.default_currency),
            external: {
                fileStore: session.readonly ? undefined : new CuxSpreadsheetFileStore(this.spreadsheetId),
                ...(geoJsonService ? { geoJsonService } : {}),
            },
            colorScheme: cookie.get("color_scheme"),
        };
        if (this.isCollaborative) {
            this.transport = new CuxBusTransport(this.env, this.spreadsheetId, {
                onReload: (message) => this.reloadAfterRestore(message),
            });
            config.transportService = this.transport;
            config.client = { id: uuid(), name: session.user?.name || _t("Anonymous"), userId: session.user?.id };
        }
        const warnings = [];
        const consoleWarn = console.warn;
        if (session.is_xlsx_data) {
            // o-spreadsheet reports what it can't convert with console.warn
            console.warn = (...args) => warnings.push(args.map(String).join(" "));
        }
        let model;
        try {
            // an xlsx file is converted here, then saved at once as a snapshot by o-spreadsheet
            model = new Model(session.data, config, session.revisions || [], Boolean(session.is_xlsx_data));
        } finally {
            console.warn = consoleWarn;
        }
        if (session.is_xlsx_data) {
            importNotes.push(...explainImportWarnings(warnings));
            if (session.user_locale && !session.readonly && this.isCollaborative) {
                model.dispatch("UPDATE_LOCALE", { locale: session.user_locale });
            }
        }
        odooDataProvider.addEventListener("data-source-updated", () =>
            model.dispatch("EVALUATE_CELLS")
        );
        if (this.isCollaborative) {
            model.on("update", this, () => this.updateCollaborationState());
            model.on("unexpected-revision-id", this, () => this.reloadOutOfSync());
            model.on("command-dispatched", this, () => {
                this.changedSinceThumbnail = true;
            });
        }
        return markRaw(model);
    }

    // ------------------------------------------------------------------
    // Collaboration
    // ------------------------------------------------------------------

    updateCollaborationState() {
        const session = this.model.session;
        const synchronized = session?.isFullySynchronized ? session.isFullySynchronized() : true;
        if (synchronized !== this.state.synchronized) {
            this.state.synchronized = synchronized;
        }
        const clients = [...(this.model.getters.getConnectedClients?.() || [])];
        const me = session?.clientId;
        const others = [...new Set(clients.filter((client) => client.id !== me).map((client) => client.name))];
        if (others.join("\n") !== this.state.others.join("\n")) {
            this.state.others = others;
        }
    }

    get syncLabel() {
        return this.state.synchronized ? _t("Saved") : _t("Saving...");
    }

    get othersLabel() {
        return _t("Also editing: %(names)s", { names: this.state.others.join(", ") });
    }

    /**
     * Save the whole content at once (the changes kept since the last
     * snapshot are merged into it), with a thumbnail.
     */
    async snapshot() {
        if (!this.model || this.state.readonly || this.left) {
            return;
        }
        const session = this.model.session;
        if (session.lastRevisionMessage && session.lastRevisionMessage.type !== "SNAPSHOT_CREATED") {
            await session.snapshot(this.model.exportData());
        }
        await this.saveThumbnail();
    }

    async saveThumbnail() {
        if (!this.changedSinceThumbnail || this.state.readonly) {
            return;
        }
        const thumbnail = await makeThumbnail(this.rootRef());
        if (thumbnail) {
            this.changedSinceThumbnail = false;
            await this.orm.silent.call("cux.spreadsheet", "save_thumbnail", [[this.spreadsheetId], thumbnail]);
        }
    }

    async leave() {
        if (this.left || !this.model) {
            return;
        }
        this.left = true;
        clearInterval(this.snapshotInterval);
        if (this.isCollaborative) {
            try {
                if (!this.state.readonly && !this.reloading) {
                    await this.saveThumbnail().catch(() => {});
                }
                // the last editor to leave also takes a snapshot
                await this.model.leaveSession({ shouldSnapshot: !this.reloading });
            } catch {
                // closing anyway: the changes are already kept on the server
            }
            this.transport?.destroy();
        }
    }

    reloadOutOfSync() {
        if (this.reloading) {
            return;
        }
        this.notification.add(
            _t("The spreadsheet was out of sync with the other editors: it was reloaded."),
            { type: "warning" }
        );
        this.reopen();
    }

    reloadAfterRestore(message) {
        if (this.reloading) {
            return;
        }
        this.notification.add(
            _t("%(user)s put back an older version of this spreadsheet: it was reloaded.", {
                user: message.user || "",
            }),
            { type: "info" }
        );
        this.reopen();
    }

    reopen() {
        this.reloading = true;
        this.actionService.doAction(
            {
                type: "ir.actions.client",
                tag: "cux_spreadsheet_action",
                name: this.state.name,
                params: { spreadsheet_id: this.spreadsheetId },
            },
            { stackPosition: "replaceCurrentAction" }
        );
    }

    // ------------------------------------------------------------------
    // Toolbar
    // ------------------------------------------------------------------

    async withBusy(callback) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await callback();
        } finally {
            this.state.busy = false;
        }
    }

    async exportFiles() {
        const { files } = await this.model.exportXLSX();
        return files;
    }

    download() {
        return this.withBusy(async () => {
            if (this.state.isPreview) {
                await download({
                    url: `/web/content/${this.attachmentId}`,
                    data: { download: "true" },
                });
                return;
            }
            const files = await this.exportFiles();
            await download({
                url: "/cux_spreadsheet/xlsx",
                data: {
                    spreadsheet_id: this.spreadsheetId,
                    files: new Blob([JSON.stringify(files)], { type: "application/json" }),
                },
            });
        });
    }

    saveAsAttachment() {
        return this.withBusy(async () => {
            const files = await this.exportFiles();
            const attachment = await this.orm.call("cux.spreadsheet", "action_export_xlsx", [
                [this.spreadsheetId],
                files,
                "new",
            ]);
            this.notification.add(
                _t("%(file)s was added to %(document)s.", {
                    file: attachment.name,
                    document: this.state.resName,
                }),
                { type: "success" }
            );
        });
    }

    replaceSource() {
        const source = this.state.sourceAttachment;
        this.dialog.add(ConfirmationDialog, {
            title: _t("Replace the original file"),
            body: _t(
                "%(file)s will be replaced by the content of this spreadsheet. A copy of the current file is kept on the spreadsheet. Formats the spreadsheet does not keep are lost in the new file.",
                { file: source.name }
            ),
            confirmLabel: _t("Replace"),
            confirm: () =>
                this.withBusy(async () => {
                    const files = await this.exportFiles();
                    await this.orm.call("cux.spreadsheet", "action_export_xlsx", [
                        [this.spreadsheetId],
                        files,
                        "replace",
                    ]);
                    this.notification.add(_t("%(file)s was replaced.", { file: source.name }), {
                        type: "success",
                    });
                }),
            cancel: () => {},
        });
    }

    get canRename() {
        const { status, readonly, isPreview, isVersion } = this.state;
        return status === "ready" && !readonly && !isPreview && !isVersion;
    }

    get previousBreadcrumb() {
        const breadcrumbs = this.env.config?.breadcrumbs || [];
        return breadcrumbs.length > 1 ? breadcrumbs[breadcrumbs.length - 2] : null;
    }

    get backTitle() {
        const previous = this.previousBreadcrumb;
        if (previous?.name) {
            return _t("Back to %(page)s", { page: previous.name });
        }
        return this.state.resName
            ? _t("Back to %(page)s", { page: this.state.resName })
            : _t("Back to the online spreadsheets");
    }

    /**
     * Back to the page the spreadsheet was opened from; when opened directly
     * (link, reload), to its document or to the list of spreadsheets.
     */
    async goBack() {
        if (this.previousBreadcrumb) {
            await this.actionService.restore();
        } else if (this.state.resModel) {
            await this.actionService.doAction(
                {
                    type: "ir.actions.act_window",
                    res_model: this.state.resModel,
                    res_id: this.state.resId,
                    views: [[false, "form"]],
                },
                { clearBreadcrumbs: true }
            );
        } else {
            await this.actionService.doAction("cux_spreadsheet.cux_spreadsheet_action_list", {
                clearBreadcrumbs: true,
            });
        }
    }

    async rename(ev) {
        const name = ev.target.value.trim();
        if (!name || name === this.state.name) {
            ev.target.value = this.state.name;
            return;
        }
        await this.orm.write("cux.spreadsheet", [this.spreadsheetId], { name });
        this.state.name = name;
        this.env.config?.setDisplayName?.(name);
    }

    // ------------------------------------------------------------------
    // Versions
    // ------------------------------------------------------------------

    openVersions() {
        this.dialog.add(CuxVersionsDialog, {
            spreadsheetId: this.spreadsheetId,
            canEdit: this.state.canEdit && !this.state.isPreview,
            onSave: (name) => this.saveVersion(name),
            onView: (version) => this.viewVersion(version.id),
            onRestore: (version) => this.confirmRestore(version.id),
        });
    }

    currentData() {
        return this.isCollaborative ? JSON.stringify(this.model.exportData()) : null;
    }

    async saveVersion(name) {
        const version = await this.orm.call("cux.spreadsheet", "action_save_version", [
            [this.spreadsheetId],
            name,
            this.currentData(),
        ]);
        this.notification.add(_t("Version saved: %(name)s", { name: version.display_name }), {
            type: "success",
        });
    }

    viewVersion(versionId) {
        this.actionService.doAction({
            type: "ir.actions.client",
            tag: "cux_spreadsheet_action",
            name: _t("Version"),
            params: { version_id: versionId },
        });
    }

    confirmRestore(versionId) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Restore this version"),
            body: _t(
                "The spreadsheet will be put back as it was in this version. Its current content is kept as a version first, so nothing is lost. Everybody editing it now gets the restored version."
            ),
            confirmLabel: _t("Restore"),
            confirm: () => this.restoreVersion(versionId),
            cancel: () => {},
        });
    }

    async restoreVersion(versionId) {
        this.reloading = true;
        try {
            await this.orm.call("cux.spreadsheet.version", "action_restore", [[versionId]], {
                current_data: this.state.isVersion ? null : this.currentData(),
            });
        } catch (error) {
            this.reloading = false;
            throw error;
        }
        this.notification.add(_t("The version was restored."), { type: "success" });
        if (this.state.isVersion) {
            // back to where the version was opened from (the spreadsheet, most of the time)
            if ((this.env.config?.breadcrumbs?.length || 0) > 1) {
                await this.actionService.restore();
            } else {
                this.reopen();
            }
        } else {
            this.reopen();
        }
    }

    openSpreadsheet() {
        this.actionService.doAction({
            type: "ir.actions.client",
            tag: "cux_spreadsheet_action",
            name: this.state.name,
            params: { spreadsheet_id: this.spreadsheetId },
        });
    }
}

registry.category("actions").add("cux_spreadsheet_action", CuxSpreadsheetAction, { force: true });
