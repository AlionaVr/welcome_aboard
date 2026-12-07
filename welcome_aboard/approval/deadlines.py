"""Deadlines of pending requests (Q8, E14): a scheduler job every minute expires overdue requests and has the
approver's reminder sent once per round. The Workflow and the outbox rules decide; this module only finds
the requests that need them."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime

from welcome_aboard.approval import transitions
from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.approval.states import PENDING
from welcome_aboard.telegram import outbox

# Requests per pass and kind; the next pass takes the rest.
BATCH = 50


def run() -> None:
	frappe.set_user("Administrator")  # Expire is allowed only to WA System, a role only Administrator holds
	expire_overdue()
	send_reminders()


def expire_overdue() -> None:
	"""E14: an overdue request expires through the Workflow, which notifies the requester and edits its messages."""
	names = frappe.get_all(
		"Access Request",
		filters={"docstatus": 1, "workflow_state": PENDING, "expires_at": ("<=", now_datetime())},
		order_by="expires_at asc",
		pluck="name",
		limit=BATCH,
	)
	for name in names:
		_each(transitions.transition, name, "Expire", "Administrator", "System", _overdue)


def send_reminders() -> None:
	"""Q8: a sync adds the reminder once it is due (`welcome_aboard.core.outbox`); only requests that lack it are
	synced, since every sync also requeues the delivered messages."""
	delay = flt(frappe.get_cached_doc("Welcome Aboard Settings").reminder_delay)
	if delay <= 0:
		return
	now = now_datetime()
	names = frappe.db.sql(
		"""
		select r.name from `tabAccess Request` r
		where r.docstatus = 1 and r.workflow_state = %(pending)s
			and r.submitted_at <= %(due_since)s and r.expires_at > %(now)s
			and exists (select 1 from `tabAccess Request Notification` n
				where n.access_request = r.name and n.round = r.notification_round and n.approver = r.approver
					and ifnull(n.message_id, '') != '' and ifnull(n.reply_to, '') = '' and n.status != 'Dropped')
			and not exists (select 1 from `tabAccess Request Notification` n
				where n.access_request = r.name and n.round = r.notification_round and n.approver = r.approver
					and ifnull(n.reply_to, '') != '')
		order by r.submitted_at
		limit %(batch)s
		""",
		{"pending": PENDING, "due_since": now - timedelta(seconds=delay), "now": now, "batch": BATCH},
		pluck=True,
	)
	for name in names:
		_each(outbox.sync_messages, name)


def _overdue(doc) -> None:
	"""The fresh read under lock: a decision or a new round may have come first."""
	if not is_pending(doc) or get_datetime(doc.expires_at) > now_datetime():
		raise transitions.Unrelated(_("The request no longer waits or is not overdue"))


def _each(step, name: str, *args) -> None:
	"""`step(name, *args)` in a transaction of its own, so a failure is logged and the other requests still go."""
	try:
		step(name, *args)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(
			f"Deadline job failed for {name}", reference_doctype="Access Request", reference_name=name
		)
