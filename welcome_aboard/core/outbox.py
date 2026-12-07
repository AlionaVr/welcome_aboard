"""Rules of the Telegram outbox (PLAN 2.2, 2.10): which messages a request should have, and how a delivery
attempt moves its row. Each function returns the field values to write; the caller reads and writes the rows.

A row without `message_id` is delivered as a send, a row with one as an edit. A row is delivered only to its
recipient's current linked chat: Telegram counts message ids per chat, and an account that was disconnected or
replaced must get no more updates.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from welcome_aboard.core import delivery

WAITING = "Waiting for Link"
QUEUED = "Queued"
SENDING = "Sending"
SENT = "Sent"
FAILED = "Failed"
DROPPED = "Dropped"
# Longer than the WA-1 client timeout (40 s), so a claim never ends while its call can still run.
LEASE = timedelta(minutes=2)
UNFINISHED = "The previous attempt did not finish"


@dataclass(frozen=True)
class Request:
	pending: bool
	round: int
	approver: str
	reminder_due: bool = False


@dataclass(frozen=True)
class Row:
	name: str
	round: int
	approver: str
	chat_id: str
	message_id: str
	status: str
	reply_to: str = ""  # set on a reminder: the message it replies to


@dataclass(frozen=True)
class SyncPlan:
	changes: dict[str, dict]  # row name -> values
	new_row: dict | None  # values of a row to add


def plan_sync(request: Request, rows: Sequence[Row], chats: Mapping[str, str], now: datetime) -> SyncPlan:
	"""What `sync_messages` changes so that the rows match the request (PLAN 2.10).

	chats: each recipient's linked chat id; a recipient who is not linked is missing or maps to "".
	"""
	changes = {}
	for row in rows:
		if row.status == DROPPED:
			continue
		if row.status == SENDING:
			# A first send may be in flight: never drop it, deliver again after its call.
			changes[row.name] = {"resync": 1}
			continue
		chat = chats.get(row.approver) or ""
		if row.message_id:
			changes[row.name] = _dropped() if row.chat_id != chat else _requeued(row, now)
		elif not _needed(request, row):
			changes[row.name] = _dropped()
		elif row.chat_id != chat:
			if row.reply_to:
				# A reminder replies to a message of its chat; the new chat gets the round's message instead.
				changes[row.name] = _dropped()
			else:
				# Not delivered yet, so it can follow the recipient to a new chat, or wait for one.
				changes[row.name] = (
					{**fresh(now), "chat_id": chat} if chat else {**fresh(None), "chat_id": ""}
				)
	return SyncPlan(changes, _new_row(request, rows, changes, chats, now))


def delivery_problem(request: Request, row: Row, chat: str) -> str | None:
	"""Why a claimed row must not be delivered (it becomes Dropped), or None."""
	if row.chat_id != chat:
		return "The approver's Telegram account changed"
	if not row.message_id and not _needed(request, row):
		return "The request no longer waits for this message"
	return None


def claim(attempts: int, max_attempts: int, now: datetime) -> dict:
	"""Values that take a due row for one attempt; Failed when an earlier claim ran out without a result."""
	if attempts >= max_attempts:
		return {"status": FAILED, "next_attempt_at": None, "resync": 0, "last_error": UNFINISHED}
	return {"status": SENDING, "attempts": attempts + 1, "next_attempt_at": now + LEASE, "resync": 0}


def after_attempt(
	result: delivery.Result,
	*,
	attempts: int,
	max_attempts: int,
	resync: bool,
	sent_now: str | None,
	now: datetime,
) -> dict:
	"""Values after an attempt (`attempts` counts it). A change during the call (`resync`) queues an edit.

	sent_now: hash of the message as just delivered, None when the row was not sent.
	"""
	if result.outcome is delivery.Outcome.SENT:
		values = {"attempts": 0, "error_code": None, "last_error": None, "rendered_hash": sent_now}
		if result.message_id is not None:
			values["message_id"] = str(result.message_id)
		return {**values, **(_queued(now) if resync else {"status": SENT, "next_attempt_at": None})}
	values = {
		"error_code": str(result.error_code) if result.error_code is not None else None,
		"last_error": result.description or None,
		"resync": 0,
	}
	wait = delivery.next_retry(result, attempts, max_attempts)
	if wait is None:
		return {**values, "status": FAILED, "next_attempt_at": None}
	return {**values, "status": QUEUED, "next_attempt_at": now + wait}


def fresh(now: datetime | None) -> dict:
	"""A new delivery: Queued when `now` is given, otherwise Waiting for Link. Re-linking retries a Failed
	send with it; nothing else does, so a blocked bot does not raise a new alert on every change."""
	status = QUEUED if now else WAITING
	return {"status": status, "next_attempt_at": now, "attempts": 0, "error_code": None, "last_error": None}


def rendered_hash(text: str, reply_markup: dict) -> str:
	"""What Telegram shows, so an edit to the same content is skipped."""
	content = json.dumps([text, reply_markup], sort_keys=True, ensure_ascii=False)
	return hashlib.sha256(content.encode()).hexdigest()


def status_text(pending: bool, row: Row | None, retrying: bool = False) -> str:
	"""`telegram_status` of a submitted request, shown to everyone who can open it, the requester included, so it
	names no Telegram error (PLAN 2.2). `row`: the newest row of the current round for the approver that is not
	Dropped; `retrying`: an earlier attempt of that row failed."""
	if pending:
		if row is None:
			return "Not sent yet"
		if row.status == WAITING:
			return "Waiting: the approver has not connected Telegram"
		if row.message_id:
			return "Sent to the approver in Telegram"
		if row.status == FAILED:
			return "Not delivered to the approver's Telegram. An Access Admin has been notified"
		return "Sending to the approver, retrying after an error" if retrying else "Sending to the approver"
	if row is None or not row.message_id:
		return "Updating the Telegram message" if row and row.status in (QUEUED, SENDING) else ""
	if row.status == SENT:
		return "The Telegram message shows the result"
	if row.status == FAILED:
		return "The Telegram message could not be updated. An Access Admin has been notified"
	return "Updating the Telegram message"


def _needed(request: Request, row: Row) -> bool:
	"""A message not delivered yet is needed only while its round waits for its recipient."""
	return request.pending and row.round == request.round and row.approver == request.approver


def _requeued(row: Row, now: datetime) -> dict:
	# A row already waiting for a retry keeps its count and error; it is only made due now.
	return _queued(now) if row.status == QUEUED else fresh(now)


def _queued(now: datetime) -> dict:
	return {"status": QUEUED, "next_attempt_at": now, "resync": 0}


def _dropped() -> dict:
	return {"status": DROPPED, "next_attempt_at": None, "resync": 0}


def _new_row(request, rows, changes, chats, now) -> dict | None:
	"""A row for the waiting approver's chat, unless one exists (a Failed one counts: see `fresh`). Once the
	reminder is due, one reminder per round, as a reply to the round's delivered message in that chat (Q8)."""
	if not request.pending:
		return None
	chat = chats.get(request.approver) or ""
	current = [row for row in rows if row.round == request.round and row.approver == request.approver]
	live = [
		row
		for row in current
		if changes.get(row.name, {}).get("status", row.status) != DROPPED
		and changes.get(row.name, {}).get("chat_id", row.chat_id) == chat
	]
	if not live:
		return {
			**fresh(now if chat else None),
			"round": request.round,
			"approver": request.approver,
			"chat_id": chat,
		}
	# Once per round, whatever became of it: a re-link sends the round's message again, not the reminder.
	if not (request.reminder_due and chat) or any(row.reply_to for row in current):
		return None
	original = next((row for row in live if row.message_id and not row.reply_to), None)
	if original is None:
		return None  # nothing to reply to yet
	return {
		**fresh(now),
		"round": request.round,
		"approver": request.approver,
		"chat_id": chat,
		"reply_to": original.message_id,
	}
