from datetime import UTC, date, datetime, timedelta
from unittest import TestCase

from welcome_aboard.core.expiry import expires_at, reminder_due

SUBMITTED = datetime(2026, 12, 4, 10, 30)
TIMEOUT = timedelta(hours=72)


class TestExpiresAt(TestCase):
	def test_timeout_ends_before_needed_by(self):
		self.assertEqual(expires_at(date(2026, 12, 20), SUBMITTED, TIMEOUT), datetime(2026, 12, 7, 10, 30))

	def test_needed_by_ends_before_timeout(self):
		self.assertEqual(expires_at(date(2026, 12, 5), SUBMITTED, TIMEOUT), datetime(2026, 12, 5, 23, 59, 59))

	def test_needed_by_today(self):
		self.assertEqual(expires_at(date(2026, 12, 4), SUBMITTED, TIMEOUT), datetime(2026, 12, 4, 23, 59, 59))

	def test_both_ends_at_the_same_moment(self):
		submitted = datetime(2026, 12, 4, 23, 59, 59)
		self.assertEqual(expires_at(date(2026, 12, 7), submitted, TIMEOUT), datetime(2026, 12, 7, 23, 59, 59))

	def test_short_demo_timeout(self):
		self.assertEqual(
			expires_at(date(2026, 12, 20), SUBMITTED, timedelta(minutes=5)), datetime(2026, 12, 4, 10, 35)
		)

	def test_timeout_must_be_positive(self):
		for timeout in [timedelta(0), timedelta(minutes=-5)]:
			with self.subTest(timeout=timeout), self.assertRaises(ValueError):
				expires_at(date(2026, 12, 20), SUBMITTED, timeout)

	def test_aware_datetime_is_refused(self):
		with self.assertRaises(ValueError):
			expires_at(date(2026, 12, 20), SUBMITTED.replace(tzinfo=UTC), TIMEOUT)


class TestReminderDue(TestCase):
	DELAY = timedelta(hours=24)
	EXPIRES = SUBMITTED + TIMEOUT

	def test_due_from_the_delay_until_expiry(self):
		for now, due in [
			(SUBMITTED + self.DELAY - timedelta(seconds=1), False),
			(SUBMITTED + self.DELAY, True),
			(self.EXPIRES - timedelta(seconds=1), True),
			(self.EXPIRES, False),
		]:
			with self.subTest(now=now):
				self.assertEqual(reminder_due(SUBMITTED, self.DELAY, self.EXPIRES, now), due)

	def test_not_due_without_a_round_or_a_positive_delay(self):
		now = SUBMITTED + timedelta(days=2)
		self.assertFalse(reminder_due(None, self.DELAY, self.EXPIRES, now))
		self.assertFalse(reminder_due(SUBMITTED, timedelta(0), self.EXPIRES, now))

	def test_a_round_that_expires_before_the_delay_gets_none(self):
		expires = SUBMITTED + timedelta(hours=12)
		self.assertFalse(reminder_due(SUBMITTED, self.DELAY, expires, SUBMITTED + self.DELAY))
