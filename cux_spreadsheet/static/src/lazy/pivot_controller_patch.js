import { patch } from "@web/core/utils/patch";
import { useSubEnv } from "@web/owl2/utils";
import { PivotController } from "@web/views/pivot/pivot_controller";

/**
 * The pivot model is not in the env of the pivot view: share it with the cog
 * menu ("Insert in an Online Spreadsheet"). The pivot view is in the lazy
 * backend bundle, so is this patch.
 */
patch(PivotController.prototype, {
    setup() {
        super.setup();
        useSubEnv({ cuxPivotModel: this.model });
    },
});
