"""An access request as the Telegram message one recipient sees (PLAN 3.4).

The glue between the document and `welcome_aboard.core.message`, which knows nothing about Frappe.
"""

import html

import frappe
from bs4 import BeautifulSoup
from frappe.utils import get_datetime, get_fullname, get_url_to_form, getdate

from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.approval.states import APPROVED, CANCELLED, EXPIRED, REJECTED
from welcome_aboard.core import message
from welcome_aboard.core.message import RenderedMessage, RequestView, ServiceLine

# T17 builds the buttons from the approver's Workflow transitions (PLAN 3.5).
DECISIONS = ("A", "R")


def render_for(doc, recipient: str) -> RenderedMessage:
	"""Decision buttons while the request waits for `recipient`; the status line once it is decided."""
	pending = is_pending(doc)
	return message.render(
		view_of(doc),
		round_no=doc.notification_round,
		actions=DECISIONS if pending and recipient == doc.approver else (),
		status=None if pending else status_line(doc, recipient),
		form_url=get_url_to_form(doc.doctype, doc.name),
	)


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
