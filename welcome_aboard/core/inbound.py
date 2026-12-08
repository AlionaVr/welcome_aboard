"""Who may act on a button press (PLAN 2.10 inbound pipeline, 3.5).

Callback data is untrusted: the pressed message's outbox row names the request, and the presser is known only from
their Telegram Link. The API gathers these facts; the rules here need no database.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Press:
	presser: str  # the ERPNext user linked to the Telegram account that pressed
	presser_chat: str  # that user's linked chat
	chat: str  # the chat the pressed message is in
	named_request: str  # the request in the callback data


@dataclass(frozen=True)
class PressedRow:
	"""The outbox row of the pressed message; None for an orphan, a message no row knows (E15)."""

	request: str
	approver: str  # the user the message was sent to
	round: int


def target(press: Press, row: PressedRow | None) -> str:
	"""The request to lock: the pressed message's own; the callback data's only for an orphan."""
	return row.request if row else press.named_request


def pressed_round(row: PressedRow | None, named_round: int) -> int:
	"""The round a press acts in: the pressed message's own; the callback data's only for an orphan, so forged data
	cannot make an old message speak for a later round (P5 review 3)."""
	return row.round if row else named_round


def problem(press: Press, row: PressedRow | None, current_approver: str) -> str | None:
	"""Why the press may not act, checked before the request's state so a stranger learns nothing; None if allowed.

	Allowed: the current approver, or the user the pressed message was sent to, pressing in their linked chat.
	For an orphan only the current approver.
	"""
	allowed = {current_approver} if row is None else {current_approver, row.approver}
	if press.presser not in allowed or press.chat != press.presser_chat:
		return "Only the approver the message was sent to can use it, from their linked chat."
	if row and row.request != press.named_request:
		return "The button data names another request than the pressed message."
	return None


def reason_problem(
	replier: str, replier_chat: str, chat: str, enabled: bool, rejected: bool, decided_by: str | None
) -> str | None:
	"""Why a reply may not set the reject reason; None if allowed (PLAN 2.10, E31).

	Allowed: the person who rejected the request, still an enabled user, replying in their linked chat. Every
	refusal reads the same, so it reveals nothing about the request's state.
	"""
	# Enabled: Frappe's set_user and permission checks never read User.enabled (v15).
	if enabled and rejected and replier == decided_by and chat == replier_chat:
		return None
	return "Only the person who rejected the request can add a reason, from their linked chat."


def related(press: Press, row: PressedRow | None, current_approver: str) -> bool:
	"""Whether a refused press concerns the request: it came from one of its messages, or from its approver.
	Anything else is a forged press naming the request, which should not litter its history."""
	return row is not None or press.presser == current_approver
