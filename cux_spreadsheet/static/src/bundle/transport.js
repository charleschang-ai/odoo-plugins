/**
 * Transport of the o-spreadsheet collaborative session over Odoo: messages
 * are sent to the server with an RPC, and the messages accepted by the server
 * (from every editor, this one included) come back through the bus.
 */
export class CuxBusTransport {
    /**
     * @param {Object} env
     * @param {number} spreadsheetId
     * @param {Object} [handlers]
     * @param {Function} [handlers.onReload] the content was replaced (restore)
     */
    constructor(env, spreadsheetId, { onReload } = {}) {
        this.orm = env.services.orm;
        this.bus = env.services.bus_service;
        this.spreadsheetId = spreadsheetId;
        this.onReload = onReload;
        this.listeners = [];
        this.channel = `cux_spreadsheet_${spreadsheetId}`;
        this.bus.addChannel(this.channel);
        this.unsubscribe = this.bus.subscribe("cux_spreadsheet/message", (payload) =>
            this.receive(payload)
        );
        this.destroyed = false;
    }

    receive({ spreadsheet_id, message }) {
        if (this.destroyed || spreadsheet_id !== this.spreadsheetId) {
            return;
        }
        if (message.type === "CUX_RELOAD") {
            this.onReload?.(message);
            return;
        }
        for (const { callback } of this.listeners) {
            callback(message);
        }
    }

    /**
     * @param {Object} message
     */
    async sendMessage(message) {
        if (this.destroyed) {
            return;
        }
        await this.orm.silent.call("cux.spreadsheet", "dispatch_spreadsheet_message", [
            [this.spreadsheetId],
            message,
        ]);
    }

    onNewMessage(id, callback) {
        this.listeners.push({ id, callback });
    }

    leave(id) {
        this.listeners = this.listeners.filter((listener) => listener.id !== id);
    }

    destroy() {
        this.destroyed = true;
        this.listeners = [];
        this.unsubscribe();
        this.bus.deleteChannel(this.channel);
    }
}
