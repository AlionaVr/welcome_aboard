"""Methods that flow WA-2 calls as the WA Integration user (PLAN 2.4, 3.5).

Business outcomes are HTTP 200 with a `code`, so "already decided" keeps the Activepieces run green; only
real failures are errors.
"""

import frappe
from frappe import _
from frappe.utils import cint

from welcome_aboard.approval import transitions
from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.core import callback_data, inbound, message
from welcome_aboard.telegram import linking, outbox, render

INTEGRATION_ROLE = "WA Integration"
DONE_TOASTS = {"Approve": "Approved ✅", "Reject": "Rejected ❌"}


@frappe.whitelist(methods=["POST"])
def decide_access_request(
	request, round, action, telegram_user_id, chat_id, message_id, callback_query_id=None
) -> dict:
	"""A press on a decision button (PLAN 2.10 inbound pipeline, 3.5).

	Callback data (`request`, `round`, `action`) is not trusted: the pressed message's outbox row names the
	request, and the presser is known only from `telegram_user_id` through Telegram Link. `chat_id` and
	`message_id` come from Telegram itself.
	"""
	frappe.only_for(INTEGRATION_ROLE)
	presser = frappe.db.get_value(
		"Telegram Link", {"telegram_user_id": str(telegram_user_id)}, ["user", "chat_id"], as_dict=True
	)
	if not presser:
		return _answer("not_linked", _("Your Telegram account is not linked to Welcome Aboard"), alert=True)
	workflow_action = callback_data.ACTIONS.get(action)
	if not workflow_action or not str(round).isdecimal():
		return _not_allowed()
	chat_id, message_id = str(chat_id), str(message_id)
	found = outbox.pressed_row(chat_id, message_id)
	row = inbound.PressedRow(found.access_request, found.approver, cint(found.round)) if found else None
	press = inbound.Press(presser.user, presser.chat_id, chat_id, str(request))
	name = inbound.target(press, row)
	round_no = inbound.pressed_round(row, int(round))

	outdated = {}

	def check(doc):
		# Authorization first, so a stranger learns nothing about the request's state (PLAN 3.5).
		problem = inbound.problem(press, row, doc.approver)
		if problem:
			related = inbound.related(press, row, doc.approver)
			raise (transitions.TransitionNotAllowed if related else transitions.Unrelated)(problem)
		if not is_pending(doc) or doc.notification_round != round_no:
			# From the locked document: a later plain read may return the snapshot taken before the lock. While
			# the request waits, a press on a message of an earlier round gets how that round ended (E4).
			toast = render.status_line(doc, presser.user) or (found and outbox.round_status(found.name))
			outdated.update(toast=toast, own=doc.decided_by == presser.user)
			raise transitions.Outdated(_("The request no longer waits for this decision."))

	result = transitions.transition(name, workflow_action, presser.user, "Telegram", check)
	if result["status"] == "not_allowed":
		return _not_allowed()
	if row is None:
		# Authorized as the current approver in their linked chat; the request is still locked.
		outbox.record_orphan(name, round_no, presser.user, chat_id, message_id)
	if result["status"] == "ok":
		return _answer("done", DONE_TOASTS[workflow_action])
	# The pressed message may still show buttons, for example after a failed edit (E3).
	outbox.request_sync(name)
	# The presser's own decision needs no alert (PLAN 3.4).
	toast = outdated["toast"] or _("This message is out of date.")
	return _answer("outdated", toast, alert=not outdated["own"])


@frappe.whitelist(methods=["POST"])
def link_telegram(token, telegram_user_id, chat_id, chat_type, username=None) -> dict:
	"""`/start <token>` in the bot (PLAN 2.7). WA-2 sends `reply` back to the chat as plain text."""
	frappe.only_for(INTEGRATION_ROLE)
	code, reply = linking.link(token, str(telegram_user_id), str(chat_id), chat_type, username)
	return {"code": code, "reply": reply}


def _not_allowed() -> dict:
	return _answer("not_allowed", _("You cannot decide on this request"), alert=True)


def _answer(code: str, toast: str, alert: bool = False) -> dict:
	return {"code": code, "toast": message.toast(toast), "show_alert": alert}
