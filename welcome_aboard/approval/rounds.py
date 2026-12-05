"""Approval rounds and the approver's ToDo (PLAN 2.10)."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.desk.form import assign_to
from frappe.utils import cint, flt, format_datetime, get_fullname, getdate, now_datetime

from welcome_aboard.approval.approver import resolve_approver
from welcome_aboard.approval.states import PENDING
from welcome_aboard.core import expiry


def start_round(doc, approver: str | None = None) -> None:
	"""Send `doc` to an approver. The only writer of the round fields; call it before the row is written."""
	doc.approver = resolve_approver(doc, approver)
	doc.approver_name = get_fullname(doc.approver)
	doc.notification_round = cint(doc.notification_round) + 1
	doc.submitted_at = now_datetime()
	doc.first_submitted_at = doc.first_submitted_at or doc.submitted_at
	timeout = timedelta(seconds=flt(frappe.get_cached_doc("Welcome Aboard Settings").approval_timeout))
	doc.expires_at = expiry.expires_at(getdate(doc.needed_by), doc.submitted_at, timeout)
	doc.add_comment(
		"Info",
		_("Round {0}: waiting for {1} to decide by {2}.").format(
			doc.notification_round, doc.approver_name, format_datetime(doc.expires_at)
		),
	)


def is_pending(doc) -> bool:
	return doc.docstatus == 1 and doc.workflow_state == PENDING


def sync_todo(doc) -> None:
	"""While `doc` is pending, the current approver has the only open ToDo; afterwards none is open.

	Call after the row is written: the assign-to API reads the stored row and shares the document with an
	assignee who cannot see it, and a share would outlive the assignment."""
	if not is_pending(doc):
		assign_to.close_all_assignments(doc.doctype, doc.name)
		return

	assigned = set(
		frappe.get_all(
			"ToDo",
			filters={"reference_type": doc.doctype, "reference_name": doc.name, "status": "Open"},
			pluck="allocated_to",
		)
	)
	for user in assigned - {doc.approver}:
		assign_to.remove(doc.doctype, doc.name, user)
	if doc.approver not in assigned:
		assign_to.add(
			{
				"assign_to": [doc.approver],
				"doctype": doc.doctype,
				"name": doc.name,
				"description": _("Approve or reject access for {0}").format(doc.employee_name),
			}
		)
