/**
 * The file store o-spreadsheet uses for the pictures inserted in a sheet:
 * they are saved as attachments of the spreadsheet.
 */
export class CuxSpreadsheetFileStore {
    /**
     * @param {number} spreadsheetId
     */
    constructor(spreadsheetId) {
        this.spreadsheetId = spreadsheetId;
    }

    /**
     * @param {File} file
     * @returns {Promise<string>} the url of the saved picture
     */
    async upload(file) {
        const form = new FormData();
        form.append("ufile", file);
        form.append("csrf_token", odoo.csrf_token);
        const response = await fetch(`/cux_spreadsheet/${this.spreadsheetId}/upload_image`, {
            method: "POST",
            body: form,
        });
        if (!response.ok) {
            throw new Error(`The picture could not be saved (${response.status})`);
        }
        const { path } = await response.json();
        return path;
    }

    /**
     * @param {string} path
     * @returns {Promise<Blob>}
     */
    async getFile(path) {
        const response = await fetch(path);
        return response.blob();
    }
}
