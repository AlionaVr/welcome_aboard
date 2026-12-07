"""An access request as the Telegram message one recipient sees (PLAN 3.4).

The glue between the document and `welcome_aboard.core.message`, which knows nothing about Frappe.
"""

import html

import frappe
from bs4 import BeautifulSoup
from frappe.model.workflow import get_workflow, has_approval_access, is_transition_condition_satisfied
from frappe.utils import cint, get_datetime, get_fullname, get_url_to_form, getdate

from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.approval.states import APPROVED, CANCELLED, EXPIRED, REJECTED
from welcome_aboard.core import callback_data, message
from welcome_aboard.core.message import RenderedMessage, RequestView, ServiceLine

# Workflow action -> button code.
CODES = {action: code for code, action in callback_data.ACTIONS.items()}


def render_row(doc, row) -> RenderedMessage:
	"""The message of one outbox row: decision buttons while the request waits for its recipient in its round,
	the status line once it no longer does. A message of an earlier round keeps how that round ended. A reminder
	(a row with `reply_to`) also names the deadline while it waits."""
	reminder = bool(row.reply_to)
	if cint(row.round) != cint(doc.notification_round):
		actions, status = (), row.round_status or None
	elif is_pending(doc):
		waits = row.approver == doc.approver
		actions = decisions(doc, row.approver) if waits else ()
		status = message.waiting(get_datetime(doc.expires_at)) if waits and reminder else None
	else:
		actions, status = (), status_line(doc, row.approver)
	return message.render(
		view_of(doc),
		round_no=cint(row.round),
		actions=actions,
		status=status,
		form_url=get_url_to_form(doc.doctype, doc.name),
		reminder=reminder,
	)


def decisions(doc, user: str) -> tuple[str, ...]:
	"""Button codes of the Workflow transitions `user` can take now (PLAN 3.5): out of the current state, with a
	code, allowed to one of their roles, passing self-approval and the condition. Frappe's own
	`get_transitions` uses the session user, and the worker runs as Administrator."""
	roles = set(frappe.get_roles(user))
	codes = []
	for transition in get_workflow(doc.doctype).transitions:
		code = CODES.get(transition.action)
		if (
			code
			and code not in codes
			and transition.state == doc.workflow_state
			and transition.allowed in roles
			and has_approval_access(user, doc, transition)
			and is_transition_condition_satisfied(transition, doc)
		):
			codes.append(code)
	return tuple(codes)


def status_line(doc, recipient: str) -> str | None:
	"""The state of a request that no longer waits, as `recipient` should read it; None while it waits."""
	state = doc.workflow_state
	if state in (APPROVED, REJECTED):
		line = message.approved if state == APPROVED else message.rejected
		return line(
			plain_text(get_fullname(doc.decided_by)),
			get_datetime(doc.decided_at),
			by_recipient=doc.decided_by == recipient,
			in_erpnext=doc.decision_channel == "ERPNext",
		)
	if state == CANCELLED:
		if amendment := frappe.db.get_value("Access Request", {"amended_from": doc.name, "docstatus": 1}):
			return message.replaced(amendment)
		by = "the requester" if doc.modified_by == doc.owner else plain_text(get_fullname(doc.modified_by))
		return message.cancelled(get_datetime(doc.modified), by)
	if state == EXPIRED:
		return message.expired(get_datetime(doc.expires_at))
	return None


def view_of(doc) -> RequestView:
	department = doc.department and frappe.db.get_value("Department", doc.department, "department_name")
	project = doc.project and frappe.db.get_value("Project", doc.project, "project_name")
	return RequestView(
		name=doc.name,
		employee_name=plain_text(doc.employee_name or doc.employee),
		requested_by=plain_text(get_fullname(doc.owner)),
		request_type=doc.request_type,
		needed_by=getdate(doc.needed_by),
		services=tuple(ServiceLine(plain_text(row.service), row.access_level) for row in doc.services),
		designation=plain_text(doc.designation),
		department=plain_text(department),
		project=plain_text(project),
		justification=plain_text(doc.justification),
	)


def plain_text(value: str | None) -> str:
	"""Frappe stores a value that contains a tag as sanitized HTML (`R&D <i>x</i>` → `R&amp;D <i>x</i>`).

	The same parser turns it back into the text the user typed; render() escapes it again for Telegram."""
	if not value:
		return ""
	# Without a tag there is nothing to strip, and the parser warns about text that looks like a file name.
	return BeautifulSoup(value, "html.parser").get_text() if "<" in value else html.unescape(value)
