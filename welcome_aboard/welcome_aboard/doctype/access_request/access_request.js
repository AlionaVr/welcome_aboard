// Copyright (c) 2026, AlionaVr and contributors
// For license information, please see license.txt

frappe.ui.form.on("Access Request", {
	refresh(frm) {
		// Reassign (PLAN 2.3, E19): for an Access Admin while the request waits; the server checks it again.
		if (
			frm.doc.docstatus === 1 &&
			frm.doc.workflow_state === "Pending Approval" &&
			frappe.user.has_role("Access Admin")
		) {
			frm.add_custom_button(__("Reassign"), () => reassign(frm));
		}
	},
});

function reassign(frm) {
	frappe
		.call({ method: "welcome_aboard.approval.reassign.approver_choices", args: { name: frm.doc.name } })
		.then(({ message: choices }) => {
			if (!choices.length) {
				frappe.msgprint(__("Nobody else can approve this request."));
				return;
			}
			frappe.prompt(
				{
					fieldname: "approver",
					fieldtype: "Select",
					label: __("New approver"),
					options: choices,
					reqd: 1,
				},
				({ approver }) =>
					frappe
						.call({
							method: "welcome_aboard.approval.reassign.reassign",
							args: { name: frm.doc.name, approver },
							freeze: true,
						})
						.then(() => frm.reload_doc()),
				__("Reassign {0}", [frm.doc.name]),
				__("Reassign")
			);
		});
}
