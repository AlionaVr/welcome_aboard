"""Walking skeleton (T38): one direct WA-1 call per message, without outbox or retries. T17 replaces it.

Both jobs run after the commit, so a rolled-back transaction never reaches Telegram. A job runs as the user
who queued it; these switch to Administrator, so their history notes do not read as that user's (PLAN 3.5).
"""

import frappe
from frappe import _
from frappe.utils import get_fullname

from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.core.delivery import Outcome
from welcome_aboard.telegram import render, wa1


def enqueue_send(name: str) -> None:
	frappe.enqueue(
		"welcome_aboard.telegram.direct.send_request", queue="short", enqueue_after_commit=True, name=name
	)


def enqueue_edit(name: str, chat_id: str, message_id: int, recipient: str) -> None:
	frappe.enqueue(
		"welcome_aboard.telegram.direct.edit_request",
		queue="short",
		enqueue_after_commit=True,
		name=name,
		chat_id=chat_id,
		message_id=message_id,
		recipient=recipient,
	)


def send_request(name: str) -> None:
	"""Send the pending request to its approver's linked chat; the result goes into the request's history."""
	frappe.set_user("Administrator")
	doc = frappe.get_doc("Access Request", name)
	if not is_pending(doc):
		return
	who = get_fullname(doc.approver)
	chat_id = frappe.db.get_value("Telegram Link", {"user": doc.approver}, "chat_id")
	if not chat_id:
		doc.add_comment("Info", _("No Telegram message: {0} has not connected Telegram.").format(who))
		return
	result = wa1.send(chat_id, render.render_for(doc, doc.approver), doc.name)
	if result.outcome == Outcome.SENT:
		doc.add_comment("Info", _("Sent to {0} in Telegram.").format(who))
	else:
		doc.add_comment(
			"Info", _("The Telegram message to {0} was not sent: {1}").format(who, _reason(result))
		)


def edit_request(name: str, chat_id: str, message_id: int, recipient: str) -> None:
	"""Show the current state in the message `recipient` pressed."""
	frappe.set_user("Administrator")
	doc = frappe.get_doc("Access Request", name)
	result = wa1.edit(chat_id, message_id, render.render_for(doc, recipient), doc.name)
	if result.outcome != Outcome.SENT:
		doc.add_comment(
			"Info",
			_("The Telegram message of {0} was not updated: {1}").format(
				get_fullname(recipient), _reason(result)
			),
		)


def _reason(result) -> str:
	return result.description or f"error {result.error_code}"
