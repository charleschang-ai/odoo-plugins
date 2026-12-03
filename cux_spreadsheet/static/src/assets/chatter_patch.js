import { Chatter } from "@mail/chatter/web_portal_project/chatter";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

/**
 * "New online spreadsheet" in the chatter top bar: a blank spreadsheet linked
 * to the document, announced by a message with a link to it.
 */
patch(Chatter.prototype, {
    setup() {
        super.setup();
        this.cuxOrm = useService("orm");
        this.cuxActionService = useService("action");
    },

    get canCreateCuxSpreadsheet() {
        const thread = this.thread();
        return Boolean(
            thread &&
                thread.id &&
                thread.model &&
                !["cux.spreadsheet", "discuss.channel"].includes(thread.model) &&
                thread.canPostMessage
        );
    },

    async onClickNewCuxSpreadsheet() {
        const thread = this.thread();
        const action = await this.cuxOrm.call("cux.spreadsheet", "action_create_for_record", [
            thread.model,
            thread.id,
        ]);
        await this.cuxActionService.doAction(action);
    },
});
