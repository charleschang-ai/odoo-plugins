import { patch } from "@web/core/utils/patch";
import { FormRenderer } from "@web/views/form/form_renderer";
import { SiaraChatterAside } from "./siara_chatter_aside";

patch(FormRenderer.prototype, {
    setup() {
        super.setup();
        // Exposed to the compiled form template via __comp__.siaraChatterAside
        // (the form compiler patch wraps the side chatter hook in it).
        this.siaraChatterAside = SiaraChatterAside;
    },
});
