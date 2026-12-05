"""Row-level access to Access Request (PLAN 2.4).

Roles grant the rights; these hooks only narrow them. Access Manager and Access Admin see every request,
everyone else only the requests they filed or must decide.
"""

import frappe

SEES_ALL_ROLES = frozenset({"Access Manager", "Access Admin"})


def sees_all(user: str) -> bool:
	# Administrator holds every role, so it sees all too.
	return not SEES_ALL_ROLES.isdisjoint(frappe.get_roles(user))


def query_conditions(user: str | None = None) -> str:
	"""`permission_query_conditions` hook: the SQL filter for lists, reports and link search."""
	user = user or frappe.session.user
	if sees_all(user):
		return ""
	user = frappe.db.escape(user)
	return f"(`tabAccess Request`.`owner` = {user} or `tabAccess Request`.`approver` = {user})"


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool | None:
	"""`has_permission` hook for a single document. False denies; None leaves the decision to the roles."""
	user = user or frappe.session.user
	if sees_all(user) or user in (doc.owner, doc.approver):
		return None
	return False
