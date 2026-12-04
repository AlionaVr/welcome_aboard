"""Outcome of a WA-1 call and the retry schedule of the outbox (PLAN 3.2, E9, E11, E12).

WA-1 returns Telegram's JSON as is. The caller passes the parsed body, or None when there is
no answer at all (timeout, connection error).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

# Wait after the 1st, 2nd, 3rd ... failed attempt; the last value repeats (E9).
BACKOFF = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(minutes=60))
NOT_MODIFIED = "message is not modified"


class Outcome(Enum):
	SENT = "sent"
	RETRY_AFTER = "retry_after"  # Telegram 429: wait parameters.retry_after seconds
	RETRY_BACKOFF = "retry_backoff"  # 5xx, no answer or an unreadable one: wait by BACKOFF
	FAILED = "failed"  # 403, chat not found, any other 4xx: a retry cannot help


@dataclass(frozen=True)
class Result:
	outcome: Outcome
	message_id: int | None = None
	error_code: int | None = None
	description: str = ""
	retry_after: int | None = None


def classify(response: object) -> Result:
	if response is None:
		return Result(Outcome.RETRY_BACKOFF, description="No answer from Activepieces")
	if not isinstance(response, Mapping) or not isinstance(response.get("ok"), bool):
		return Result(Outcome.RETRY_BACKOFF, description=f"Unexpected answer: {str(response)[:200]}")
	if response["ok"]:
		result = response.get("result")
		message_id = result.get("message_id") if isinstance(result, Mapping) else None
		return Result(Outcome.SENT, message_id=message_id if _is_int(message_id) else None)

	code = response.get("error_code")
	description = str(response.get("description") or "")
	if not _is_int(code):
		return Result(Outcome.RETRY_BACKOFF, description=description or "Telegram error without a code")
	if code == 400 and NOT_MODIFIED in description:
		# The message already shows this content: an earlier edit got through.
		return Result(Outcome.SENT)
	if code == 429:
		parameters = response.get("parameters")
		retry_after = parameters.get("retry_after") if isinstance(parameters, Mapping) else None
		if _is_int(retry_after) and retry_after > 0:
			return Result(
				Outcome.RETRY_AFTER, error_code=code, description=description, retry_after=retry_after
			)
		return Result(Outcome.RETRY_BACKOFF, error_code=code, description=description)
	if code >= 500:
		return Result(Outcome.RETRY_BACKOFF, error_code=code, description=description)
	return Result(Outcome.FAILED, error_code=code, description=description)


def next_retry(result: Result, attempts: int, max_attempts: int) -> timedelta | None:
	"""Wait before the next attempt, or None when the outbox row becomes Failed.

	attempts: attempts made so far, the one that produced ``result`` included.
	"""
	if result.outcome is Outcome.SENT:
		raise ValueError("A sent message needs no retry")
	if attempts < 1:
		raise ValueError(f"attempts must be at least 1, got {attempts}")
	if result.outcome is Outcome.FAILED or attempts >= max_attempts:
		return None
	if result.outcome is Outcome.RETRY_AFTER:
		return timedelta(seconds=result.retry_after)
	return BACKOFF[min(attempts, len(BACKOFF)) - 1]


def _is_int(value: object) -> bool:
	# JSON true would pass isinstance(value, int).
	return isinstance(value, int) and not isinstance(value, bool)
