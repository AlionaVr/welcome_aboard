"""Methods that flow WA-2 calls as the WA Integration user (PLAN 2.4, 3.5).

Business outcomes are HTTP 200 with a `code`, so "already decided" keeps the Activepieces run green; only
real failures are errors.
"""

import frappe
from frappe import _
from frappe.utils import cint

from welcome_aboard.approval import transitions
from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.approval.states import REJECTED
from welcome_aboard.core import callback_data, inbound, message
from welcome_aboard.telegram import linking, outbox, render

INTEGRATION_ROLE = "WA Integration"
DONE_TOASTS = {"Approve": "Approved ✅", "Reject": "Rejected ❌"}
NOT_LINKED = "Your Telegram account is not linked to Welcome Aboard"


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
	presser = _linked(telegram_user_id)
	if not presser:
		return _answer("not_linked", _(NOT_LINKED), alert=True)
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


@frappe.whitelist(methods=["POST"])
def add_decision_reason(chat_id, message_id, telegram_user_id, text) -> dict:
	"""A reply to a bot message (PLAN 3.3, Q7): the person who rejected the request may give the reason.

	The replied message's outbox row names the request, and the replier is known only from `telegram_user_id`
	through Telegram Link (E31). Each reply overwrites the reason and track_changes keeps the earlier ones (E32).
	WA-2 sends `reply` back to the chat as plain text.
	"""
	frappe.only_for(INTEGRATION_ROLE)
	replier = _linked(telegram_user_id)
	if not replier:
		return {"code": "not_linked", "reply": _(NOT_LINKED) + "."}
	reason, shortened = message.reason("" if text is None else str(text))
	if not reason:
		frappe.throw(_("The reason is empty."))  # Telegram sends no empty text, so only a broken caller does
	chat_id = str(chat_id)
	found = outbox.pressed_row(chat_id, str(message_id))
	refused = {
		"code": "not_allowed",
		"reply": _("Only the person who rejected a request can add a reason, by replying to its message."),
	}
	if not found:
		return refused

	def check(doc):
		enabled = bool(frappe.db.get_value("User", replier.user, "enabled"))
		rejected = doc.workflow_state == REJECTED
		if problem := inbound.reason_problem(
			replier.user, replier.chat_id, chat_id, enabled, rejected, doc.decided_by
		):
			raise transitions.TransitionNotAllowed(problem)

	def store(doc):
		if doc.decision_comment != reason:  # the same reply again changes nothing
			doc.decision_comment = reason
			# As the replier with their own rights, the same save as typing the reason in the desk.
			doc.save()
		return doc

	name = found.access_request
	result = transitions.transition(name, "Add reason", replier.user, "Telegram", check, store)
	if result["status"] != "ok":
		return refused
	if shortened:
		reply = _("Reason saved for {0}, shortened to {1} characters.").format(name, message.REASON_LIMIT)
	else:
		reply = _("Reason saved for {0}.").format(name)
	return {"code": "saved", "reply": reply}


def _linked(telegram_user_id) -> dict | None:
	"""The ERPNext user and linked chat of a Telegram account (PLAN 2.10 `resolve_presser`)."""
	return frappe.db.get_value(
		"Telegram Link", {"telegram_user_id": str(telegram_user_id)}, ["user", "chat_id"], as_dict=True
	)


def _not_allowed() -> dict:
	return _answer("not_allowed", _("You cannot decide on this request"), alert=True)


def _answer(code: str, toast: str, alert: bool = False) -> dict:
	return {"code": code, "toast": message.toast(toast), "show_alert": alert}
