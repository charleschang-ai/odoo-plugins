import { patch } from "@web/core/utils/patch";
import { append, createElement, extractAttributes, setAttributes } from "@web/core/utils/xml";
import { FormCompiler } from "@web/views/form/form_compiler";

/**
 * mail's form_compiler patch appends the chatter container as a sibling of
 * .o_form_sheet_bg. On wide screens (layout SIDE_CHATTER / EXTERNAL_COMBO_XXL)
 * it becomes the side "discussion area" next to the form sheet.
 *
 * This patch (applied after mail's, since web_chatter_panel depends on mail)
 * wraps that side chatter hook in our SiaraChatterAside component so it gets a
 * draggable width and a collapse/expand toggle. Bottom layouts are left
 * untouched and keep the exact native t-if behavior.
 */

const ASIDE_LAYOUTS = '["SIDE_CHATTER", "EXTERNAL_COMBO_XXL"]';
const BOTTOM_LAYOUTS = '["BOTTOM_CHATTER", "EXTERNAL_COMBO"]';

patch(FormCompiler.prototype, {
    compile(node, params) {
        const res = super.compile(node, params);
        if (!res || !res.querySelectorAll) {
            return res;
        }
        // The chatter hook emitted next to the sheet bg is the one without the
        // o-isInFormSheetBg class (that clone belongs to the COMBO layout).
        const hook = Array.from(res.querySelectorAll(".o-mail-Form-chatter")).find(
            (el) => !el.classList.contains("o-isInFormSheetBg")
        );
        if (!hook) {
            return res;
        }
        const hasPreview = Boolean(res.querySelector(".o_attachment_preview"));
        // Aside branch: a clone of the hook rendered inside our wrapper.
        // The original hook stays where mail put it and only renders in the
        // bottom layouts, so the native bottom chatter is untouched.
        const asideHook = hook.cloneNode(true);
        asideHook.classList.remove("o-mail-ChatterContainer", "o-mail-Form-chatter");
        asideHook.classList.add("asta_chatter_inner");
        // Drop the native layout-dependent class toggle (o-aside / mt-4): the
        // wrapper carries the aside classes itself.
        extractAttributes(asideHook, ["t-attf-class"]);
        setAttributes(asideHook, { "t-if": "true" });

        // t-component must live on a <t> node (QWeb restriction).
        const wrapper = createElement("t");
        setAttributes(wrapper, {
            "t-component": "__comp__.siaraChatterAside",
            "t-if": `!__comp__.env.inDialog and ${ASIDE_LAYOUTS}.includes(__comp__.mailLayout(${hasPreview}))`,
        });
        hook.parentNode.insertBefore(wrapper, hook);
        append(wrapper, asideHook);

        setAttributes(hook, {
            "t-if": `!__comp__.env.inDialog and ${BOTTOM_LAYOUTS}.includes(__comp__.mailLayout(${hasPreview}))`,
        });
        return res;
    },
});
