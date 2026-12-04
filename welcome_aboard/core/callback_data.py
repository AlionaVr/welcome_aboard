"""Callback data of the decision buttons: ``wa|<request>|<round>|<action>`` (PLAN 3.5).

Telegram limits callback data to 64 bytes. Any client can send any data back, so ``decode``
treats it as untrusted input: it never raises and returns None for anything malformed.
"""

from dataclasses import dataclass

PREFIX = "wa"
SEPARATOR = "|"
MAX_BYTES = 64

# Button code -> workflow action. Only these actions ever become buttons.
ACTIONS = {"A": "Approve", "R": "Reject"}


@dataclass(frozen=True)
class CallbackData:
	request: str
	round_no: int
	action: str

	@property
	def workflow_action(self) -> str:
		return ACTIONS[self.action]


def encode(request: str, round_no: int, action: str) -> str:
	"""Build the callback data of one button; raises ValueError on a programming error."""
	if not request or SEPARATOR in request:
		raise ValueError(f"Invalid request name for callback data: {request!r}")
	if isinstance(round_no, bool) or not isinstance(round_no, int) or round_no < 1:
		raise ValueError(f"Round must be a positive integer, got {round_no!r}")
	if action not in ACTIONS:
		raise ValueError(f"Unknown action code: {action!r}")
	data = SEPARATOR.join((PREFIX, request, str(round_no), action))
	size = _size(data)
	if size > MAX_BYTES:
		raise ValueError(f"Callback data is {size} bytes, Telegram allows {MAX_BYTES}: {data!r}")
	return data


def decode(data: object) -> CallbackData | None:
	"""Parse callback data from Telegram; None when it is not well-formed data of ours."""
	if not isinstance(data, str) or _size(data) > MAX_BYTES:
		return None
	parts = data.split(SEPARATOR)
	if len(parts) != 4:
		return None
	prefix, request, round_text, action = parts
	if prefix != PREFIX or not request or action not in ACTIONS:
		return None
	# Canonical form only: "01", "+1" or non-ASCII digits are never produced by encode.
	if not (round_text.isascii() and round_text.isdigit()) or round_text.startswith("0"):
		return None
	return CallbackData(request, int(round_text), action)


def _size(data: str) -> int:
	# surrogatepass: a lone surrogate from a JSON payload must not raise.
	return len(data.encode("utf-8", "surrogatepass"))
