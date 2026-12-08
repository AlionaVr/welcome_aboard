// Copyright (c) 2026, AlionaVr and contributors
// For license information, please see license.txt

frappe.ui.form.on("Access Request", {
	before_load(frm) {
		return prefill_own_employee(frm);
	},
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

// A new request is most often for the requester: their own Employee is filled in if it is
// active (E26 refuses another), and they can change it. ERPNext puts the user's Employee, of
// any status, in boot.user.employee. The form waits for before_load's promise before it
// renders; the value goes into the model only, so Frappe's trigger_link_fields fetches name,
// designation and department once, as for any default value.
function prefill_own_employee(frm) {
	const employee = frappe.boot.user.employee;
	if (!frm.is_new() || frm.doc.employee || frm.doc.amended_from || !employee) return;
	if (!frappe.model.can_read("Employee")) return; // get_value would show a permission error
	return Promise.resolve(
		frappe.db.get_value("Employee", { name: employee, status: "Active" }, "name")
	)
		.then((r) => {
			if (r?.message?.name && !frm.doc.employee) frm.doc.employee = r.message.name;
		})
		.catch(() => {}); // a failed lookup must not keep the form from opening
}

function reassign(frm) {
	frappe
		.call({
			method: "welcome_aboard.approval.reassign.approver_choices",
			args: { name: frm.doc.name },
		})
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
