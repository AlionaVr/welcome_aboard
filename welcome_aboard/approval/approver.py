"""Who decides a request (PLAN 2.5): the requester's line manager, else the default approver from Settings."""

import frappe
from frappe import _

APPROVER_ROLE = "Access Approver"


def resolve_approver(doc, chosen: str | None = None) -> str:
	"""The approver for `doc`, or an error that says why nobody qualifies.

	`chosen` is an admin's pick on Reassign; it must pass the same rules."""
	if chosen:
		if problem := approver_problem(chosen, doc):
			frappe.throw(problem, title=_("Cannot assign this approver"))
		return chosen

	candidates = (
		(
			_("Line manager"),
			line_manager(doc.owner),
			_("the requester's Employee record has no Reports To with an ERPNext user"),
		),
		(
			_("Default approver"),
			frappe.get_cached_doc("Welcome Aboard Settings").default_approver,
			_("not set in Welcome Aboard Settings"),
		),
	)
	reasons = []
	for label, user, missing in candidates:
		problem = approver_problem(user, doc) if user else missing
		if not problem:
			return user
		reasons.append(f"{label}: {problem}.")
	frappe.throw(
		"<br>".join(
			[
				_("Nobody can approve this request."),
				*reasons,
				_("Ask an Access Admin to fix the Employee record or set a default approver."),
			]
		),
		title=_("No approver"),
	)


def approver_problem(user: str, doc=None) -> str | None:
	"""Why `user` cannot approve `doc`, or None. Without `doc`, only the user's own state is checked."""
	if doc is not None:
		# Self-approval is impossible from the start (PLAN 2.6 p.1).
		if user == doc.owner:
			return _("{0} filed the request").format(user)
		if user == frappe.db.get_value("Employee", doc.employee, "user_id"):
			return _("{0} is the employee the access is for").format(user)
	if not frappe.db.get_value("User", user, "enabled"):
		return _("{0} is disabled or does not exist").format(user)
	# Without the role the workflow offers no Approve or Reject buttons.
	if APPROVER_ROLE not in frappe.get_roles(user):
		return _("{0} does not have the {1} role").format(user, APPROVER_ROLE)
	return None


def line_manager(requester: str) -> str | None:
	"""The ERPNext user of the requester's Reports To, from the active Employee record linked to the requester."""
	manager = frappe.db.get_value("Employee", {"user_id": requester, "status": "Active"}, "reports_to")
	return frappe.db.get_value("Employee", manager, "user_id") if manager else None
