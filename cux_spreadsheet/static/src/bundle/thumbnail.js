const WIDTH = 480;
const HEIGHT = 300;

/**
 * A small picture of the top left of the visible sheet, as a base64 JPEG
 * (without the data URL prefix), or null when the grid is not drawn.
 *
 * @param {HTMLElement} root element holding the spreadsheet
 * @returns {Promise<string|null>}
 */
export async function makeThumbnail(root) {
    const grid = root?.querySelector?.(".o-grid canvas");
    if (!grid || !grid.width || !grid.height) {
        return null;
    }
    const ratio = grid.width / grid.getBoundingClientRect().width || 1;
    // a bit more than the card shows, so the text stays readable
    const sourceWidth = Math.min(grid.width, WIDTH * 1.3 * ratio);
    const sourceHeight = Math.min(grid.height, HEIGHT * 1.3 * ratio);
    const canvas = document.createElement("canvas");
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    const context = canvas.getContext("2d");
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, WIDTH, HEIGHT);
    const scale = Math.min(WIDTH / sourceWidth, HEIGHT / sourceHeight);
    context.drawImage(grid, 0, 0, sourceWidth, sourceHeight, 0, 0, sourceWidth * scale, sourceHeight * scale);
    return canvas.toDataURL("image/jpeg", 0.7).split(",")[1];
}
