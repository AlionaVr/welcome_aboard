"""Calls flow WA-1, which sends or edits one Telegram message and returns Telegram's answer as is (PLAN 3.2)."""

import frappe
import requests

from welcome_aboard.core import delivery
from welcome_aboard.core.message import PARSE_MODE, RenderedMessage

# Longer than the Activepieces webhook timeout (AP_WEBHOOK_TIMEOUT_SECONDS = 30), so its answer can arrive.
TIMEOUT_SECONDS = 40


def send(
	chat_id: str, rendered: RenderedMessage, request: str, reply_to: str | None = None
) -> delivery.Result:
	telegram = {"chat_id": chat_id, **_content(rendered)}
	if reply_to:
		# A reminder quotes the round's message; if the approver deleted it, it is sent without the quote.
		telegram["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
	return call("send", telegram, request)


def edit(chat_id: str, message_id: int, rendered: RenderedMessage, request: str) -> delivery.Result:
	return call("edit", {"chat_id": chat_id, "message_id": message_id, **_content(rendered)}, request)


def call(op: str, telegram: dict, request: str) -> delivery.Result:
	"""POST one WA-1 call; `request` only labels the run in the Activepieces history."""
	settings = frappe.get_cached_doc("Welcome Aboard Settings")
	secret = settings.get_password("activepieces_secret", raise_exception=False)
	if not settings.activepieces_url or not secret:
		return delivery.Result(
			delivery.Outcome.FAILED,
			description="Outbound Webhook URL or Shared Secret is empty in Welcome Aboard Settings",
		)
	try:
		response = requests.post(
			settings.activepieces_url,
			json={"op": op, "telegram": telegram, "request": {"name": request}},
			headers={"X-WA-Secret": secret},
			timeout=TIMEOUT_SECONDS,
		)
	except requests.RequestException as e:
		# The type is enough to tell a timeout from a refused connection; the text would repeat the URL.
		return delivery.Result(
			delivery.Outcome.RETRY_BACKOFF, description=f"No answer from Activepieces: {type(e).__name__}"
		)
	try:
		body = response.json()
	except ValueError:
		body = f"HTTP {response.status_code}, not JSON"
	return delivery.classify(body)


def _content(rendered: RenderedMessage) -> dict:
	return {"text": rendered.text, "parse_mode": PARSE_MODE, "reply_markup": rendered.reply_markup}
