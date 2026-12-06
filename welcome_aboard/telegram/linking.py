"""Linking an ERPNext user to their Telegram account (PLAN 2.7, E25, E37).

The user asks for a one-time deep link, the bot gets `/start <token>`, and WA-2 passes it to `link_telegram`.
Tokens live only in the Redis cache, so an unused one simply expires.
"""

import re
import secrets

import frappe
from frappe import _
from frappe.utils import get_fullname

from welcome_aboard.approval.permissions import ADMIN_ROLE
from welcome_aboard.approval.states import PENDING
from welcome_aboard.telegram import direct, render

TOKEN_TTL_SECONDS = 15 * 60
CONNECT_ROLES = ("Access Approver", ADMIN_ROLE)
# token_urlsafe(24) gives 32 characters of the deep-link alphabet (A-Z, a-z, 0-9, _ and -, at most 64).
TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")


@frappe.whitelist(methods=["POST"])
def get_connect_link() -> dict:
	"""A one-time `t.me` link that connects the Telegram account which presses Start to the current user."""
	frappe.only_for(CONNECT_ROLES)
	bot = (frappe.db.get_single_value("Welcome Aboard Settings", "bot_username") or "").lstrip("@")
	if not bot:
		frappe.throw(
			_("Bot Username is empty in Welcome Aboard Settings. Ask an Access Admin to fill it in.")
		)
	token = secrets.token_urlsafe(24)
	frappe.cache.setex(_key(token), TOKEN_TTL_SECONDS, frappe.session.user)
	return {"url": f"https://t.me/{bot}?start={token}", "minutes": TOKEN_TTL_SECONDS // 60}


def link(
	token: str, telegram_user_id: str, chat_id: str, chat_type: str, username: str | None
) -> tuple[str, str]:
	"""`/start <token>` from the bot. Returns (code, reply); the reply is the bot's plain-text answer."""
	# Taken before any check: a token is spent by its first use, whatever the outcome (E25).
	user = _take(token)
	# Approval messages go only to private chats, whose id is the user's id; a group has seen the token (E37).
	if chat_type != "private" or chat_id != telegram_user_id:
		return "not_private", _(
			"Connect in a private chat with the bot, not in a group. This link no longer works: "
			"press Connect Telegram in Welcome Aboard again."
		)
	if not user:
		return "token_invalid", _(
			"This link has expired or was already used. Press Connect Telegram in Welcome Aboard again."
		)
	if frappe.db.exists("Telegram Link", {"telegram_user_id": telegram_user_id, "user": ("!=", user)}):
		return "already_linked_elsewhere", _(
			"This Telegram account is already connected to another Welcome Aboard user. "
			"Ask an Access Admin to disconnect it."
		)

	exists = frappe.db.exists("Telegram Link", user)
	old_chat = exists and frappe.db.get_value("Telegram Link", user, "chat_id")
	session_user = frappe.session.user
	try:
		# Written as the linked user, so the history shows who connected; they may only read the row.
		frappe.set_user(user)
		row = frappe.get_doc("Telegram Link", user) if exists else frappe.new_doc("Telegram Link", user=user)
		row.update({"telegram_user_id": telegram_user_id, "username": username or None})
		row.save(ignore_permissions=True)
	finally:
		frappe.set_user(session_user)

	if row.chat_id != old_chat:
		# T17's outbox replaces this: the new chat gets every request that waits for this approver.
		for name in frappe.get_all(
			"Access Request",
			filters={"approver": user, "docstatus": 1, "workflow_state": PENDING},
			pluck="name",
		):
			direct.enqueue_send(name)
	# The full name only: whoever redeems a forwarded link must not learn the login.
	reply = _("Connected to Welcome Aboard as {0}. Approval requests will arrive in this chat.").format(
		render.plain_text(get_fullname(user))
	)
	if old_chat and old_chat != row.chat_id:
		reply += " " + _("The Telegram account connected before is disconnected.")
	return "linked", reply


def _take(token) -> str | None:
	"""The user the token was made for, deleting it in the same step, so two presses cannot both use it."""
	if not isinstance(token, str) or not TOKEN.fullmatch(token):
		return None
	user = frappe.cache.getdel(_key(token))
	return user.decode() if user else None


def _key(token: str) -> bytes:
	return frappe.cache.make_key(f"wa:telegram_link_token:{token}")
