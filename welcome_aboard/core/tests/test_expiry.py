from datetime import UTC, date, datetime, timedelta
from unittest import TestCase

from welcome_aboard.core.expiry import expires_at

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
