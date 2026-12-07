"""When a pending request expires (decision Q8, PLAN 2.2).

Frappe stores naive datetimes in the site's time zone, so every value here is naive.
"""

from datetime import date, datetime, time, timedelta

# Last second of the day keeps expires_at on the needed_by date in messages and lists.
END_OF_DAY = time(23, 59, 59)


def expires_at(needed_by: date, submitted_at: datetime, timeout: timedelta) -> datetime:
	"""The end of needed_by or the end of the approval timeout, whichever comes first."""
	if submitted_at.tzinfo is not None:
		raise ValueError("submitted_at must be naive, in the site's time zone")
	if timeout <= timedelta(0):
		raise ValueError(f"The approval timeout must be positive, got {timeout}")
	return min(datetime.combine(needed_by, END_OF_DAY), submitted_at + timeout)


def reminder_due(
	submitted_at: datetime | None, delay: timedelta, expires: datetime | None, now: datetime
) -> bool:
	"""The approver's reminder is due once `delay` has passed since the round started, until the round expires."""
	if submitted_at is None or delay <= timedelta(0):
		return False
	return submitted_at + delay <= now and (expires is None or now < expires)
