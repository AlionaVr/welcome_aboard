"""Methods that flow WA-2 calls as the WA Integration user (PLAN 2.4, 3.5).

Business outcomes are HTTP 200 with a `code`, so "already decided" keeps the Activepieces run green; only
real failures are errors.
"""

import frappe
from frappe import _

from welcome_aboard.approval import transitions
from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.core import callback_data, message
from welcome_aboard.telegram import direct, linking, render

INTEGRATION_ROLE = "WA Integration"
DONE_TOASTS = {"Approve": "Approved ✅", "Reject": "Rejected ❌"}


@frappe.whitelist(methods=["POST"])
def decide_access_request(
	request, round, action, telegram_user_id, chat_id, message_id, callback_query_id=None
) -> dict:
	"""A press on a decision button. Callback data (`request`, `round`, `action`) is not trusted: the presser is
	known only from `telegram_user_id` through Telegram Link.

	Walking skeleton (T38): the request comes from the callback data and only its current approver, pressing in
	their linked chat, may decide. T19 locates the request by the pressed message instead (PLAN 2.10).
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

	def check(doc):
		# Authorization first, so a stranger learns nothing about the request's state (PLAN 3.5).
		if doc.approver != presser.user or str(chat_id) != presser.chat_id:
			raise transitions.TransitionNotAllowed(
				_("Only the current approver can decide, from their linked chat.")
			)
		if not is_pending(doc) or doc.notification_round != int(round):
			raise transitions.Outdated(_("The request no longer waits for this decision."))

	result = transitions.transition(request, workflow_action, presser.user, "Telegram", check)
	if result["status"] == "not_allowed":
		return _not_allowed()

	doc = frappe.get_doc("Access Request", request)
	if not is_pending(doc) and str(message_id).isdecimal():
		direct.enqueue_edit(doc.name, presser.chat_id, int(message_id), presser.user)
	if result["status"] == "ok":
		return _answer("done", DONE_TOASTS[workflow_action])
	# The presser's own decision needs no alert (PLAN 3.4).
	toast = render.status_line(doc, presser.user) or _("This message is out of date.")
	return _answer("outdated", toast, alert=doc.decided_by != presser.user)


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
