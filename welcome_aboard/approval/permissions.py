"""Row-level access to Access Request, Telegram Link and the outbox (PLAN 2.4).

Roles grant the rights; these hooks only narrow them. Access Admin may use its rights on every request and
Access Manager may read every request; everyone else reaches only the requests they filed or must decide.
An approver reads only their own Telegram Link and the outbox rows addressed to them.
"""

import frappe

ADMIN_ROLE = "Access Admin"
MANAGER_ROLE = "Access Manager"
READ_PTYPES = frozenset({"read", "select", "report", "export", "print", "email"})


def sees_all(user: str) -> bool:
	# Administrator holds every role, so it sees all too.
	return not {ADMIN_ROLE, MANAGER_ROLE}.isdisjoint(frappe.get_roles(user))


def query_conditions(user: str | None = None) -> str:
	"""`permission_query_conditions` hook: the SQL filter for lists, reports and link search."""
	user = user or frappe.session.user
	if sees_all(user):
		return ""
	user = frappe.db.escape(user)
	return f"(`tabAccess Request`.`owner` = {user} or `tabAccess Request`.`approver` = {user})"


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool | None:
	"""`has_permission` hook for a single document. False denies; None leaves the decision to the roles.

	Frappe checks a document after applying the REST body, so owner and approver come from the stored row."""
	user = user or frappe.session.user
	stored = (
		doc.name and frappe.db.get_value(doc.doctype, doc.name, ["owner", "approver"], as_dict=True)
	) or doc
	if doc.owner != stored.owner:
		return False  # a request never moves to another requester
	roles = frappe.get_roles(user)
	if ADMIN_ROLE in roles or user in (stored.owner, stored.approver):
		return None
	if MANAGER_ROLE in roles and (ptype or "read") in READ_PTYPES:
		return None
	return False


def link_query_conditions(user: str | None = None) -> str:
	"""`permission_query_conditions` hook for Telegram Link."""
	user = user or frappe.session.user
	if sees_all_links(user):
		return ""
	return f"`tabTelegram Link`.`user` = {frappe.db.escape(user)}"


def link_has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool | None:
	"""`has_permission` hook for Telegram Link; the roles decide what each may do with the rows it reaches."""
	user = user or frappe.session.user
	return None if sees_all_links(user) or doc.user == user else False


def sees_all_links(user: str) -> bool:
	return sees_all(user) or "System Manager" in frappe.get_roles(user)


def outbox_query_conditions(user: str | None = None) -> str:
	"""`permission_query_conditions` hook for Access Request Notification."""
	user = user or frappe.session.user
	if sees_all_links(user):
		return ""
	return f"`tabAccess Request Notification`.`approver` = {frappe.db.escape(user)}"


def outbox_has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool | None:
	"""`has_permission` hook for Access Request Notification: an approver opens only the rows sent to them."""
	user = user or frappe.session.user
	return None if sees_all_links(user) or doc.approver == user else False


def check_amend(doc) -> None:
	"""From before_insert: Frappe checks only `create` for an amendment, so check `amend` on the original."""
	if doc.amended_from and not doc.flags.ignore_permissions:
		frappe.has_permission(doc.doctype, "amend", doc=doc.amended_from, throw=True)
