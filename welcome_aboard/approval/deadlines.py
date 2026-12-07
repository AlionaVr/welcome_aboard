"""Pending requests, every minute (Q8, E14, E13): the scheduler job expires overdue requests, has the approver's
reminder sent once per round and sends messages still waiting for a link that now exists. The Workflow and the
outbox rules decide; this module only finds the requests that need them."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime

from welcome_aboard.approval import transitions
from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.approval.states import PENDING
from welcome_aboard.core.outbox import WAITING
from welcome_aboard.telegram import outbox

# Requests per pass and kind; the next pass takes the rest.
BATCH = 50


def run() -> None:
	frappe.set_user("Administrator")  # Expire is allowed only to WA System, a role only Administrator holds
	expire_overdue()
	send_reminders()
	send_waiting_for_link()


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


def send_waiting_for_link() -> None:
	"""E13: a request sent to a user while they were connecting Telegram for the first time can keep its Waiting
	for Link row, because the link's re-sync did not see the request yet (P5 review 2). The next pass sends it."""
	names = frappe.db.sql(
		"""
		select distinct r.name from `tabAccess Request` r
		join `tabAccess Request Notification` n on n.access_request = r.name
			and n.round = r.notification_round and n.approver = r.approver
		join `tabTelegram Link` l on l.name = r.approver
		where r.docstatus = 1 and r.workflow_state = %(pending)s and n.status = %(waiting)s
		order by r.name
		limit %(batch)s
		""",
		{"pending": PENDING, "waiting": WAITING, "batch": BATCH},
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
		frappe.db.commit()  # or the next request's rollback takes the entry with it (P5 review 9)
