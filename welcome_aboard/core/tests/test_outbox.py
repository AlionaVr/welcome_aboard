from datetime import datetime, timedelta
from unittest import TestCase

from welcome_aboard.core import outbox
from welcome_aboard.core.delivery import Outcome, Result
from welcome_aboard.core.outbox import (
	DROPPED,
	FAILED,
	QUEUED,
	SENDING,
	SENT,
	WAITING,
	Request,
	Row,
	after_attempt,
	claim,
	delivery_problem,
	plan_sync,
	status_text,
)

NOW = datetime(2026, 12, 7, 10, 0)
APPROVER = "manager-a"
CHAT = "111"
PENDING = Request(pending=True, round=1, approver=APPROVER)
DECIDED = Request(pending=False, round=1, approver=APPROVER)


def row(name="r1", *, round=1, approver=APPROVER, chat_id=CHAT, message_id="", status=QUEUED, reply_to=""):
	return Row(name, round, approver, chat_id, message_id, status, reply_to)


def sync(request, rows, chats=None):
	return plan_sync(request, rows, {APPROVER: CHAT} if chats is None else chats, NOW)


class TestPlanSync(TestCase):
	def test_pending_request_without_rows_gets_a_queued_row(self):
		plan = sync(PENDING, [])
		self.assertEqual(plan.changes, {})
		self.assertEqual(plan.new_row["status"], QUEUED)
		self.assertEqual(plan.new_row["chat_id"], CHAT)
		self.assertEqual((plan.new_row["round"], plan.new_row["approver"]), (1, APPROVER))
		self.assertEqual(plan.new_row["next_attempt_at"], NOW)

	def test_unlinked_approver_gets_a_waiting_row(self):
		plan = sync(PENDING, [], chats={})
		self.assertEqual(plan.new_row["status"], WAITING)
		self.assertEqual(plan.new_row["chat_id"], "")
		self.assertIsNone(plan.new_row["next_attempt_at"])

	def test_existing_row_is_enough_whatever_its_state(self):
		for status in (WAITING, QUEUED, SENDING, SENT, FAILED):
			with self.subTest(status=status):
				chat = "" if status == WAITING else CHAT
				chats = {} if status == WAITING else None
				self.assertIsNone(sync(PENDING, [row(chat_id=chat, status=status)], chats).new_row)

	def test_failed_send_is_not_retried_by_a_sync(self):
		plan = sync(PENDING, [row(status=FAILED)])
		self.assertEqual(plan.changes, {})
		self.assertIsNone(plan.new_row)

	def test_dropped_row_does_not_count(self):
		plan = sync(PENDING, [row(status=DROPPED)])
		self.assertEqual(plan.changes, {})
		self.assertEqual(plan.new_row["status"], QUEUED)

	def test_delivered_message_is_queued_for_a_rerender(self):
		for status in (SENT, FAILED):
			with self.subTest(status=status):
				plan = sync(DECIDED, [row(message_id="5", status=status)])
				values = plan.changes["r1"]
				self.assertEqual(values["status"], QUEUED)
				self.assertEqual(values["next_attempt_at"], NOW)
				self.assertEqual(values["attempts"], 0)
				self.assertIsNone(values["last_error"])
				self.assertIsNone(plan.new_row)

	def test_queued_edit_keeps_its_attempts_and_becomes_due(self):
		values = sync(DECIDED, [row(message_id="5", status=QUEUED)]).changes["r1"]
		self.assertEqual(values, {"status": QUEUED, "next_attempt_at": NOW, "resync": 0})

	def test_sending_row_gets_resync_and_is_never_dropped(self):
		for message_id in ("", "5"):
			with self.subTest(message_id=message_id):
				plan = sync(DECIDED, [row(message_id=message_id, status=SENDING)], chats={})
				self.assertEqual(plan.changes, {"r1": {"resync": 1}})

	def test_undelivered_rows_are_dropped_once_not_needed(self):
		cases = {
			"decided": (DECIDED, row()),
			"waiting row of a decided request": (DECIDED, row(chat_id="", status=WAITING)),
			"earlier round": (Request(True, 2, APPROVER), row(round=1)),
			"other approver": (Request(True, 1, "manager-b"), row()),
		}
		for label, (request, r) in cases.items():
			with self.subTest(label):
				chats = {APPROVER: CHAT, "manager-b": "222"}
				self.assertEqual(sync(request, [r], chats).changes["r1"]["status"], DROPPED)

	def test_message_in_another_chat_is_dropped_and_a_fresh_one_added(self):
		plan = sync(PENDING, [row(chat_id="999", message_id="5", status=SENT)])
		self.assertEqual(plan.changes["r1"]["status"], DROPPED)
		self.assertEqual(plan.new_row["chat_id"], CHAT)

	def test_message_of_a_disconnected_approver_is_dropped(self):
		plan = sync(PENDING, [row(message_id="5", status=SENT)], chats={})
		self.assertEqual(plan.changes["r1"]["status"], DROPPED)
		self.assertEqual(plan.new_row["status"], WAITING)

	def test_waiting_row_follows_a_new_link(self):
		plan = sync(PENDING, [row(chat_id="", status=WAITING)])
		self.assertEqual(plan.changes["r1"]["status"], QUEUED)
		self.assertEqual(plan.changes["r1"]["chat_id"], CHAT)
		self.assertIsNone(plan.new_row)

	def test_undelivered_row_follows_the_approver_to_a_new_chat(self):
		plan = sync(PENDING, [row(chat_id="999", status=FAILED)])
		self.assertEqual(plan.changes["r1"]["status"], QUEUED)
		self.assertEqual(plan.changes["r1"]["chat_id"], CHAT)
		self.assertEqual(plan.changes["r1"]["attempts"], 0)
		self.assertIsNone(plan.new_row)

	def test_undelivered_row_waits_when_the_approver_disconnects(self):
		plan = sync(PENDING, [row(status=QUEUED)], chats={})
		self.assertEqual(plan.changes["r1"]["status"], WAITING)
		self.assertEqual(plan.changes["r1"]["chat_id"], "")
		self.assertIsNone(plan.new_row)

	def test_new_round_keeps_old_messages_and_adds_one(self):
		request = Request(True, 2, APPROVER)
		plan = sync(request, [row(message_id="5", status=SENT)])
		self.assertEqual(plan.changes["r1"]["status"], QUEUED)
		self.assertEqual(plan.new_row["round"], 2)

	def test_sync_is_idempotent(self):
		first = sync(PENDING, [])
		r = row(status=first.new_row["status"])
		self.assertEqual(sync(PENDING, [r]), outbox.SyncPlan({}, None))


class TestReminder(TestCase):
	DUE = Request(pending=True, round=1, approver=APPROVER, reminder_due=True)

	def test_due_reminder_replies_to_the_delivered_message(self):
		plan = sync(self.DUE, [row(message_id="77", status=SENT)])
		self.assertEqual(plan.new_row["reply_to"], "77")
		self.assertEqual((plan.new_row["status"], plan.new_row["chat_id"]), (QUEUED, CHAT))
		self.assertEqual((plan.new_row["round"], plan.new_row["approver"]), (1, APPROVER))

	def test_not_due_adds_nothing(self):
		self.assertIsNone(sync(PENDING, [row(message_id="77", status=SENT)]).new_row)

	def test_once_per_round_whatever_became_of_it(self):
		for status in (QUEUED, SENT, FAILED, DROPPED):
			with self.subTest(status=status):
				reminder = row("r2", message_id="", status=status, reply_to="77")
				self.assertIsNone(sync(self.DUE, [row(message_id="77", status=SENT), reminder]).new_row)

	def test_an_earlier_rounds_reminder_does_not_count(self):
		rows = [
			row("r1", round=1, message_id="70", status=SENT, reply_to=""),
			row("r2", round=1, reply_to="70", status=SENT, message_id="71"),
		]
		rows.append(row("r3", round=2, message_id="80", status=SENT))
		due = Request(pending=True, round=2, approver=APPROVER, reminder_due=True)
		self.assertEqual(sync(due, rows).new_row["reply_to"], "80")

	def test_no_reminder_before_the_message_is_delivered(self):
		for status in (QUEUED, SENDING, FAILED):
			with self.subTest(status=status):
				self.assertIsNone(sync(self.DUE, [row(status=status)]).new_row)

	def test_no_reminder_for_an_unlinked_approver(self):
		self.assertIsNone(sync(self.DUE, [row(chat_id="", status=WAITING)], chats={}).new_row)

	def test_no_reminder_for_a_decided_request(self):
		decided = Request(pending=False, round=1, approver=APPROVER, reminder_due=True)
		self.assertIsNone(sync(decided, [row(message_id="77", status=SENT)]).new_row)

	def test_a_missing_message_comes_before_the_reminder(self):
		# The message of the round went to another chat: the new chat gets the message first.
		plan = sync(self.DUE, [row(chat_id="999", message_id="77", status=SENT)])
		self.assertNotIn("reply_to", plan.new_row)

	def test_an_unsent_reminder_does_not_follow_the_approver_to_a_new_chat(self):
		rows = [row("r1", message_id="77", status=SENT), row("r2", reply_to="77")]
		plan = sync(self.DUE, rows, chats={APPROVER: "555"})
		self.assertEqual((plan.changes["r1"]["status"], plan.changes["r2"]["status"]), (DROPPED, DROPPED))
		self.assertEqual((plan.new_row["chat_id"], plan.new_row.get("reply_to")), ("555", None))

	def test_an_unsent_reminder_is_dropped_once_the_request_is_decided(self):
		decided = Request(pending=False, round=1, approver=APPROVER)
		plan = sync(decided, [row("r1", message_id="77", status=SENT), row("r2", reply_to="77")])
		self.assertEqual(plan.changes["r2"]["status"], DROPPED)
		self.assertEqual(plan.changes["r1"]["status"], QUEUED)


class TestDeliveryProblem(TestCase):
	def test_current_send_and_any_edit_in_the_linked_chat_go_out(self):
		self.assertIsNone(delivery_problem(PENDING, row(), CHAT))
		self.assertIsNone(delivery_problem(DECIDED, row(message_id="5"), CHAT))

	def test_other_chat_and_unneeded_send_are_dropped(self):
		self.assertIsNotNone(delivery_problem(PENDING, row(), "999"))
		self.assertIsNotNone(delivery_problem(PENDING, row(message_id="5"), ""))
		self.assertIsNotNone(delivery_problem(DECIDED, row(), CHAT))
		self.assertIsNotNone(delivery_problem(Request(True, 2, APPROVER), row(), CHAT))


class TestClaim(TestCase):
	def test_claim_counts_the_attempt_and_sets_the_lease(self):
		self.assertEqual(
			claim(2, 8, NOW),
			{"status": SENDING, "attempts": 3, "next_attempt_at": NOW + outbox.LEASE, "resync": 0},
		)

	def test_claim_after_the_last_attempt_fails(self):
		values = claim(8, 8, NOW)
		self.assertEqual(values["status"], FAILED)
		self.assertEqual(values["last_error"], outbox.UNFINISHED)


class TestAfterAttempt(TestCase):
	def attempt(self, result, attempts=1, resync=False, sent_now="h"):
		return after_attempt(
			result, attempts=attempts, max_attempts=3, resync=resync, sent_now=sent_now, now=NOW
		)

	def test_sent_stores_the_message_id_and_resets_attempts(self):
		values = self.attempt(Result(Outcome.SENT, message_id=42), attempts=2)
		self.assertEqual(values["status"], SENT)
		self.assertEqual(values["message_id"], "42")
		self.assertEqual(values["attempts"], 0)
		self.assertEqual(values["rendered_hash"], "h")
		self.assertIsNone(values["next_attempt_at"])

	def test_edit_keeps_the_message_id(self):
		self.assertNotIn("message_id", self.attempt(Result(Outcome.SENT)))

	def test_change_during_the_call_queues_an_edit(self):
		values = self.attempt(Result(Outcome.SENT, message_id=42), resync=True)
		self.assertEqual(values["status"], QUEUED)
		self.assertEqual(values["message_id"], "42")
		self.assertEqual(values["next_attempt_at"], NOW)
		self.assertEqual(values["resync"], 0)

	def test_retry_waits_by_backoff(self):
		values = self.attempt(Result(Outcome.RETRY_BACKOFF, error_code=502, description="Bad Gateway"))
		self.assertEqual(values["status"], QUEUED)
		self.assertEqual(values["next_attempt_at"], NOW + timedelta(minutes=1))
		self.assertEqual((values["error_code"], values["last_error"]), ("502", "Bad Gateway"))

	def test_retry_after_is_respected(self):
		values = self.attempt(Result(Outcome.RETRY_AFTER, error_code=429, retry_after=7))
		self.assertEqual(values["next_attempt_at"], NOW + timedelta(seconds=7))

	def test_last_attempt_fails(self):
		values = self.attempt(Result(Outcome.RETRY_BACKOFF, description="No answer"), attempts=3)
		self.assertEqual(values["status"], FAILED)
		self.assertIsNone(values["next_attempt_at"])

	def test_permanent_error_fails_even_with_resync(self):
		values = self.attempt(Result(Outcome.FAILED, error_code=403, description="Forbidden"), resync=True)
		self.assertEqual(values["status"], FAILED)
		self.assertEqual(values["resync"], 0)


class TestRenderedHash(TestCase):
	def test_same_content_same_hash_and_markup_counts(self):
		markup = {"inline_keyboard": [[{"text": "Open", "url": "http://x"}]]}
		self.assertEqual(outbox.rendered_hash("a", markup), outbox.rendered_hash("a", dict(markup)))
		self.assertNotEqual(
			outbox.rendered_hash("a", markup), outbox.rendered_hash("a", {"inline_keyboard": []})
		)
		self.assertNotEqual(outbox.rendered_hash("a", markup), outbox.rendered_hash("b", markup))


class TestStatusText(TestCase):
	def test_pending(self):
		cases = [
			(None, False, "Not sent yet"),
			(row(chat_id="", status=WAITING), False, "Waiting: the approver has not connected Telegram"),
			(row(status=QUEUED), False, "Sending to the approver"),
			(row(status=QUEUED), True, "Sending to the approver, retrying after an error"),
			(row(status=SENDING), False, "Sending to the approver"),
			(row(message_id="5", status=SENT), False, "Sent to the approver in Telegram"),
			(row(message_id="5", status=QUEUED), True, "Sent to the approver in Telegram"),
			(
				row(status=FAILED),
				False,
				"Not delivered to the approver's Telegram. An Access Admin has been notified",
			),
		]
		for r, retrying, text in cases:
			with self.subTest(text):
				self.assertEqual(status_text(True, r, retrying), text)

	def test_decided(self):
		cases = [
			(None, ""),
			(row(status=FAILED), ""),
			(row(status=SENDING), "Updating the Telegram message"),
			(row(message_id="5", status=QUEUED), "Updating the Telegram message"),
			(row(message_id="5", status=SENT), "The Telegram message shows the result"),
			(
				row(message_id="5", status=FAILED),
				"The Telegram message could not be updated. An Access Admin has been notified",
			),
		]
		for r, text in cases:
			with self.subTest(text):
				self.assertEqual(status_text(False, r), text)
