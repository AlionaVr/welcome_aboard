"""The Telegram outbox (PLAN 2.10): one Access Request Notification row per message.

`request_sync` and `sync_messages` decide which messages a request should have; they render nothing. The
delivery worker claims one due row at a time, renders the request's current state and calls WA-1. The rules
are in `welcome_aboard.core.outbox`; this module reads and writes the rows.
"""

import time
from datetime import timedelta

import frappe
from frappe.utils import cint, flt, get_datetime, now_datetime

from welcome_aboard.approval.rounds import is_pending
from welcome_aboard.approval.states import PENDING
from welcome_aboard.core import expiry
from welcome_aboard.core import outbox as rules
from welcome_aboard.core.delivery import Outcome, Result
from welcome_aboard.telegram import render, wa1

DOCTYPE = "Access Request Notification"
ROW_FIELDS = ["name", "round", "approver", "chat_id", "message_id", "status", "reply_to"]
# Rows per scheduler pass; the next pass takes the rest.
BATCH = 20
# No new claim after this: the last WA-1 call (up to wa1.TIMEOUT_SECONDS) still ends well inside the 300 s
# timeout of the default queue (Frappe v15), so no send is killed after Telegram has sent it (P4 review).
PASS_SECONDS = 300 - 3 * wa1.TIMEOUT_SECONDS


def request_sync(name: str, submitted: bool = False, round_ended: tuple[int, str] | None = None) -> None:
	"""Run `sync_messages(name)` once, just before this transaction commits; a rollback forgets it.
	`submitted`: the request is submitted in this transaction, so it has no rows yet. `round_ended`: (round, how it
	ended) for the round `start_round` just closed.

	A rollback to a savepoint keeps the callback (v15 source), which is harmless: the sync reads the state
	that is actually committed."""
	requested = frappe.flags.wa_sync_requests
	if requested is None:
		requested = frappe.flags.wa_sync_requests = {}
		frappe.db.before_commit.add(_run_requested_syncs)
		frappe.db.after_rollback.add(_forget_requested_syncs)
	entry = requested.setdefault(name, {"submitted": True, "round_ended": None})
	entry["submitted"] = entry["submitted"] and submitted
	entry["round_ended"] = round_ended or entry["round_ended"]


def skip_sync(name: str) -> None:
	"""Forget the sync `request_sync` registered for `name` in this transaction: a past request of the demo
	history (`welcome_aboard.demo`) is made up, so it must never get a Telegram message."""
	(frappe.flags.wa_sync_requests or {}).pop(name, None)


def _run_requested_syncs() -> None:
	requested = frappe.flags.pop("wa_sync_requests", None) or {}
	for name in sorted(requested):
		sync_messages(name, **requested[name])


def _forget_requested_syncs() -> None:
	frappe.flags.pop("wa_sync_requests", None)


def sync_messages(name: str, submitted: bool = False, round_ended: tuple[int, str] | None = None) -> None:
	"""Make the rows of request `name` match its state (PLAN 2.10); queued rows are delivered after commit.
	`round_ended`: (round, how it ended), written to that round's rows so their messages keep it (E4)."""
	# The request lock serializes syncs of one request; the row locks keep a worker from claiming a row
	# while it is being changed here.
	doc = frappe.get_doc("Access Request", name, for_update=True)
	# A request submitted in this transaction has no rows, and only holders of its lock add any. The locking
	# read would also lock the index gap a new row goes into, and two submits at once deadlock on it (T22).
	rows = (
		[]
		if submitted
		else frappe.db.get_values(
			DOCTYPE, {"access_request": name}, ROW_FIELDS, as_dict=True, order_by="creation", for_update=True
		)
	)
	if round_ended:
		# Here, under the row locks the sync takes anyway: an update earlier in the transaction would hold the
		# rows' index range through the ToDo work, and a submit next to it deadlocked on that (P5 review 1).
		ended_round, ended_status = round_ended
		for row in rows:
			if cint(row.round) == ended_round:
				frappe.db.set_value(DOCTYPE, row.name, "round_status", ended_status, update_modified=False)
	recipients = {row.approver for row in rows} | {doc.approver}
	# Under lock: a plain read returns this transaction's snapshot, which may predate a re-link (T22).
	plan = rules.plan_sync(
		_request_of(doc), [_row_of(row) for row in rows], _chats(recipients, lock=True), now_datetime()
	)
	due = []
	for row_name, values in plan.changes.items():
		_write(row_name, values)
		if values.get("status") == rules.QUEUED:
			due.append(row_name)
	if plan.new_row:
		row = frappe.get_doc({"doctype": DOCTYPE, "access_request": name, **plan.new_row})
		row.insert(ignore_permissions=True)  # a system record; nobody has create on the outbox
		if row.status == rules.QUEUED:
			due.append(row.name)
	for row_name in due:
		enqueue_delivery(row_name)


def lock_requests_of(user: str) -> list[str]:
	"""Lock, in name order, the requests `relink(user)` syncs: those waiting for `user` and those with
	messages to them. Call before changing the user's Telegram Link: a sync holds its request while it reads
	the link, so changing the link first could deadlock with it (T22)."""
	pending = frappe.get_all(
		"Access Request",
		filters={"approver": user, "docstatus": 1, "workflow_state": PENDING},
		pluck="name",
	)
	with_rows = frappe.get_all(
		DOCTYPE, filters={"approver": user, "status": ("!=", rules.DROPPED)}, pluck="access_request"
	)
	names = sorted(set(pending) | set(with_rows))
	for name in names:
		frappe.db.get_value("Access Request", name, "name", for_update=True)
	return names


def relink(user: str, names: list[str]) -> None:
	"""`user` connected Telegram again (PLAN 3.5, E12, E13), and `names` came from `lock_requests_of(user)`:
	failed sends get another try, and each request is synced, which moves undelivered rows to the new chat,
	drops messages of any other chat and adds the missing ones. A request submitted after the link is written
	reads it in its own sync; one submitted just before is re-synced by the delivery worker."""
	failed = {"approver": user, "status": rules.FAILED, "message_id": ("is", "not set")}
	now = now_datetime()
	for name in names:
		# Locked, so this read is current.
		doc = frappe.db.get_value(
			"Access Request", name, ["docstatus", "workflow_state", "approver"], as_dict=True, for_update=True
		)
		if is_pending(doc) and doc.approver == user:
			for row in frappe.db.get_values(
				DOCTYPE, {**failed, "access_request": name}, "name", for_update=True
			):
				_write(row[0], rules.fresh(now))
				# The sync below sees no change in this row, so it would wait for the scheduler pass.
				enqueue_delivery(row[0])
		request_sync(name)


def pressed_row(chat_id: str, message_id: str) -> dict | None:
	"""The row of a pressed message. Telegram numbers messages per chat, so chat and message id name it."""
	if not (chat_id and message_id):
		return None
	return frappe.db.get_value(
		DOCTYPE,
		{"chat_id": chat_id, "message_id": message_id},
		["name", "access_request", "approver", "round"],
		as_dict=True,
	)


def record_orphan(name: str, round_no: int, user: str, chat_id: str, message_id: str) -> None:
	"""Adopt a pressed message that no row knows (E15: a send that timed out after Telegram had sent it), so
	`sync_messages` keeps it up to date. The caller holds the request's lock and has authorized `user`.
	Locking reads only: a plain one returns the snapshot taken before the lock (REPEATABLE READ)."""
	if frappe.db.get_value(DOCTYPE, {"chat_id": chat_id, "message_id": message_id}, "name", for_update=True):
		return  # a press of the same message got the lock first and recorded it
	current = frappe.db.get_value("Access Request", name, "notification_round", for_update=True)
	if not 1 <= round_no <= cint(current):
		return
	ended = frappe.db.get_value(
		DOCTYPE,
		{"access_request": name, "round": round_no, "round_status": ("is", "set")},
		"round_status",
		for_update=True,
	)
	frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"access_request": name,
			"round": round_no,
			"approver": user,
			"chat_id": chat_id,
			"message_id": message_id,
			"status": rules.SENT,
			"round_status": ended,
		}
	).insert(ignore_permissions=True)  # a system row: nobody creates outbox rows in the desk


def round_status(row: str) -> str | None:
	"""How the round of outbox row `row` ended, e.g. "Reassigned to …"; None while it runs. Locked by name: the
	caller holds the row's request, and a plain read could return a snapshot from before the round ended."""
	return frappe.db.get_value(DOCTYPE, row, "round_status", for_update=True)


def status_text(doc) -> str | None:
	"""The virtual `telegram_status` field of a request (PLAN 2.2); None for a draft."""
	if doc.docstatus == 0:
		return None
	found = frappe.get_all(
		DOCTYPE,
		filters={
			"access_request": doc.name,
			"round": cint(doc.notification_round),
			"approver": doc.approver,
			"status": ("!=", rules.DROPPED),
			"reply_to": ("is", "not set"),  # the status is about the round's message, not its reminder
		},
		fields=[*ROW_FIELDS, "attempts"],
		order_by="creation desc",
		limit=1,
	)
	row = found[0] if found else None
	return rules.status_text(is_pending(doc), row and _row_of(row), bool(row and cint(row.attempts)))


def enqueue_delivery(row: str) -> None:
	frappe.enqueue(
		"welcome_aboard.telegram.outbox.deliver", queue="short", enqueue_after_commit=True, row=row
	)


def deliver(row: str) -> None:
	"""After-commit job for one row; does nothing if the row is not due or another worker has it."""
	# A job runs as the user who queued it; the outbox history should read as the system's.
	frappe.set_user("Administrator")
	claimed = _claim(row)
	if claimed:
		_deliver_claimed(*claimed)


def deliver_due() -> None:
	"""Scheduler pass every minute: due retries and claims that ran out (a worker stopped mid-call)."""
	frappe.set_user("Administrator")
	started = time.monotonic()
	for _ in range(BATCH):
		if time.monotonic() - started > PASS_SECONDS:
			return  # the next pass takes the rest
		claimed = _claim()
		if not claimed:
			return
		_deliver_claimed(*claimed)


def _claim(name: str | None = None) -> tuple[str, int] | None:
	"""Take the next due row (or row `name` if due) in a transaction of its own, committed before any call."""
	now = now_datetime()
	filters = {"status": ("in", (rules.QUEUED, rules.SENDING)), "next_attempt_at": ("<=", now)}
	if name:
		filters["name"] = name
	found = frappe.db.get_values(
		DOCTYPE,
		filters,
		["name", "attempts"],
		as_dict=True,
		order_by="next_attempt_at asc",
		limit=1,
		for_update=True,
		skip_locked=True,
	)
	if not found:
		frappe.db.commit()  # releases the gap locks of the search
		return None
	row = found[0]
	values = rules.claim(cint(row.attempts), _max_attempts(), now)
	if values["status"] == rules.SENDING:
		# The claim is not a delivery event, so it leaves no history.
		frappe.db.set_value(DOCTYPE, row.name, values, update_modified=False)
	else:
		_write(row.name, values)
	frappe.db.commit()
	return (row.name, values["attempts"]) if values["status"] == rules.SENDING else None


def _deliver_claimed(name: str, attempts: int) -> None:
	row = frappe.get_doc(DOCTYPE, name)
	doc = frappe.get_doc("Access Request", row.access_request)
	chat = _chats({row.approver}).get(row.approver, "")
	problem = rules.delivery_problem(_request_of(doc), _row_of(row), chat)
	if problem:
		if chat != row.chat_id:
			# The link changed after the sync that planned this row, so a sync plans the current chat (T22).
			# The request is locked before `_finish` locks the row: the order every sync uses.
			frappe.db.get_value("Access Request", row.access_request, "name", for_update=True)
			request_sync(row.access_request)
		_finish(
			name,
			attempts,
			{"status": rules.DROPPED, "next_attempt_at": None, "resync": 0, "last_error": problem},
		)
		return
	rendered = render.render_row(doc, row)
	shown = rules.rendered_hash(rendered.text, rendered.reply_markup)
	# No transaction stays open during the HTTP call.
	frappe.db.commit()
	if not row.message_id:
		result = wa1.send(row.chat_id, rendered, doc.name, reply_to=row.reply_to)
	elif shown == row.rendered_hash:
		result = Result(Outcome.SENT)  # Telegram already shows this
	else:
		result = wa1.edit(row.chat_id, int(row.message_id), rendered, doc.name)
	_finish(name, attempts, result=result, shown=shown)


def _finish(name: str, attempts: int, values: dict | None = None, *, result=None, shown=None) -> None:
	"""Write the attempt's outcome, unless the claim ran out and another worker has taken the row."""
	row = frappe.get_doc(DOCTYPE, name, for_update=True)
	if row.status != rules.SENDING or cint(row.attempts) != attempts:
		frappe.db.commit()
		frappe.logger("welcome_aboard").warning(f"{name}: claim lost, result of attempt {attempts} dropped")
		return
	if values is None:
		values = rules.after_attempt(
			result,
			attempts=attempts,
			max_attempts=_max_attempts(),
			resync=bool(row.resync),
			sent_now=shown,
			now=now_datetime(),
		)
	row.update(values)
	row.save(ignore_permissions=True)  # a system record; nobody has write on the outbox
	if row.status == rules.QUEUED and get_datetime(row.next_attempt_at) <= now_datetime():
		enqueue_delivery(name)  # the request changed during the call
	frappe.db.commit()


def _write(name: str, values: dict) -> None:
	if set(values) == {"resync"}:
		# A note for the worker that holds the row, not a delivery event.
		frappe.db.set_value(DOCTYPE, name, values, update_modified=False)
		return
	# Under lock: a plain read returns this transaction's snapshot, which may predate the request lock
	# (REPEATABLE READ), and saving that copy fails the timestamp check (P4 review).
	row = frappe.get_doc(DOCTYPE, name, for_update=True)
	row.update(values)
	# A save, so the history keeps every attempt and Notifications see the status change (PLAN 2.8, 2.9).
	row.save(ignore_permissions=True)  # a system record; nobody has write on the outbox


def _request_of(doc) -> rules.Request:
	reminder_due = expiry.reminder_due(
		# get_datetime(None) is now (v15), so an empty value stays None.
		doc.submitted_at and get_datetime(doc.submitted_at),
		timedelta(seconds=flt(frappe.get_cached_doc("Welcome Aboard Settings").reminder_delay)),
		doc.expires_at and get_datetime(doc.expires_at),
		now_datetime(),
	)
	return rules.Request(is_pending(doc), cint(doc.notification_round), doc.approver, reminder_due)


def _row_of(row) -> rules.Row:
	return rules.Row(
		row.name,
		cint(row.round),
		row.approver,
		row.chat_id or "",
		row.message_id or "",
		row.status,
		row.reply_to or "",
	)


def _chats(users: set, lock: bool = False) -> dict:
	"""Linked chat of each user who has one (Telegram Link is named by its user). `lock`: a current read that
	waits for a link being changed; shared, so syncs do not wait for each other."""
	users = sorted(user for user in users if user)
	if not users:
		return {}
	links = frappe.db.sql(
		f"select name, chat_id from `tabTelegram Link` where name in %(users)s{' lock in share mode' if lock else ''}",
		{"users": users},
		as_dict=True,
	)
	return {link.name: link.chat_id for link in links}


def _max_attempts() -> int:
	return max(1, cint(frappe.get_cached_doc("Welcome Aboard Settings").max_delivery_attempts))
