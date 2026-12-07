"""Reassign (PLAN 2.3, E19): an Access Admin sends a pending request to another approver in a new round. The
desk button calls these methods; the rules are in `transitions` (the Reassign action) and `start_round`."""

import frappe
from frappe import _
from frappe.utils import get_fullname

from welcome_aboard.approval.approver import APPROVER_ROLE, approver_problem
from welcome_aboard.approval.transitions import check_reassign, is_admin


@frappe.whitelist(methods=["POST"])
def reassign(name: str, approver: str) -> dict:
	"""Start a new round of `name` with `approver`: the old message shows "Reassigned to …", the ToDo moves and
	the new approver gets a message."""
	_only_admin()
	doc = frappe.get_doc("Access Request", name, for_update=True)
	# The stored spelling: the rules compare user names exactly, while a lookup ignores case (P5 review 11).
	doc.flags.wa_reassign_to = frappe.db.get_value("User", approver, "name") or approver
	doc.save()  # checks write permission; `transitions.process` validates and starts the round
	return {"approver": doc.approver, "round": doc.notification_round}


@frappe.whitelist()
def approver_choices(name: str) -> list[dict]:
	"""Users who could take over `name`: the same rules as any approver (2.5), without the current one and the
	Access Admin asking. Read here, because an Access Admin may have no read access to User."""
	_only_admin()
	doc = frappe.get_doc("Access Request", name)
	doc.check_permission("read")
	check_reassign(doc, frappe.session.user)
	users = set(
		frappe.get_all("Has Role", filters={"role": APPROVER_ROLE, "parenttype": "User"}, pluck="parent")
	)
	return sorted(
		(
			{"value": user, "label": get_fullname(user)}
			for user in users - {doc.approver, frappe.session.user}
			if not approver_problem(user, doc)
		),
		key=lambda choice: choice["label"],
	)


def _only_admin() -> None:
	if not is_admin(frappe.session.user):
		frappe.throw(_("Only an Access Admin can reassign a request."), frappe.PermissionError)
