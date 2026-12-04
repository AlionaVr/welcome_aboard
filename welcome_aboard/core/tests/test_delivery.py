from datetime import timedelta
from unittest import TestCase

from welcome_aboard.core.delivery import Outcome, Result, classify, next_retry


def error(code, description, **extra):
	return {"ok": False, "error_code": code, "description": description, **extra}


class TestClassify(TestCase):
	def test_send_returns_the_message_id(self):
		result = classify({"ok": True, "result": {"message_id": 42, "chat": {"id": 7}}})
		self.assertEqual(result, Result(Outcome.SENT, message_id=42))

	def test_edit_without_a_message_object_is_sent(self):
		self.assertEqual(classify({"ok": True, "result": True}), Result(Outcome.SENT))

	def test_message_is_not_modified_counts_as_sent(self):
		response = error(
			400,
			"Bad Request: message is not modified: specified new message content and reply markup "
			"are exactly the same as a current content and reply markup of the message",
		)
		self.assertEqual(classify(response), Result(Outcome.SENT))

	def test_429_waits_retry_after(self):
		response = error(429, "Too Many Requests: retry after 7", parameters={"retry_after": 7})
		result = classify(response)
		self.assertEqual(result.outcome, Outcome.RETRY_AFTER)
		self.assertEqual(result.retry_after, 7)
		self.assertEqual(result.error_code, 429)

	def test_429_without_a_usable_retry_after_backs_off(self):
		for parameters in [None, {}, {"retry_after": "7"}, {"retry_after": 0}, {"retry_after": True}]:
			with self.subTest(parameters=parameters):
				response = error(429, "Too Many Requests", parameters=parameters)
				self.assertEqual(classify(response).outcome, Outcome.RETRY_BACKOFF)

	def test_server_errors_back_off(self):
		for code in [500, 502, 504]:
			with self.subTest(code=code):
				self.assertEqual(classify(error(code, "Bad Gateway")).outcome, Outcome.RETRY_BACKOFF)

	def test_timeout_backs_off(self):
		self.assertEqual(classify(None).outcome, Outcome.RETRY_BACKOFF)

	def test_unreadable_answers_back_off(self):
		cases = [
			"oops",
			[],
			{"statusCode": 401, "message": "Unauthorized"},  # Activepieces refused the shared secret
			{"ok": "true", "result": {"message_id": 1}},
			{"ok": False, "description": "no code"},
			{"ok": False, "error_code": "400", "description": "code as text"},
		]
		for response in cases:
			with self.subTest(response=response):
				self.assertEqual(classify(response).outcome, Outcome.RETRY_BACKOFF)

	def test_client_errors_fail(self):
		cases = [
			(403, "Forbidden: bot was blocked by the user"),
			(400, "Bad Request: chat not found"),
			(400, "Bad Request: can't parse entities: Unsupported start tag"),
			(400, "Bad Request: message to edit not found"),
			(401, "Unauthorized"),
		]
		for code, description in cases:
			with self.subTest(description=description):
				self.assertEqual(
					classify(error(code, description)),
					Result(Outcome.FAILED, error_code=code, description=description),
				)


class TestNextRetry(TestCase):
	BACKOFF = Result(Outcome.RETRY_BACKOFF, error_code=502)

	def test_backoff_schedule(self):
		minutes = [next_retry(self.BACKOFF, attempts, max_attempts=10) for attempts in range(1, 7)]
		self.assertEqual(minutes, [timedelta(minutes=m) for m in (1, 5, 15, 60, 60, 60)])

	def test_retry_after_is_honoured(self):
		result = Result(Outcome.RETRY_AFTER, error_code=429, retry_after=7)
		self.assertEqual(next_retry(result, attempts=1, max_attempts=5), timedelta(seconds=7))

	def test_gives_up_after_max_attempts(self):
		self.assertIsNone(next_retry(self.BACKOFF, attempts=5, max_attempts=5))
		result = Result(Outcome.RETRY_AFTER, error_code=429, retry_after=7)
		self.assertIsNone(next_retry(result, attempts=5, max_attempts=5))

	def test_failed_is_never_retried(self):
		result = Result(Outcome.FAILED, error_code=403)
		self.assertIsNone(next_retry(result, attempts=1, max_attempts=5))

	def test_invalid_calls_are_refused(self):
		with self.assertRaises(ValueError):
			next_retry(Result(Outcome.SENT, message_id=1), attempts=1, max_attempts=5)
		with self.assertRaises(ValueError):
			next_retry(self.BACKOFF, attempts=0, max_attempts=5)
