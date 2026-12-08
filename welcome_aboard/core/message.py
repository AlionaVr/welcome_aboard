"""Text and inline keyboard of an access request message in Telegram (PLAN 3.4, E24).

Messages are sent with parse_mode=HTML (PLAN 3.2), so every user value is escaped. Telegram's
4096-character limit counts the text after entity parsing; it is measured here in UTF-16 code
units, which is never less than what Telegram counts.
"""

import html
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from welcome_aboard.core import callback_data

PARSE_MODE = "HTML"
TEXT_LIMIT = 4096
# answerCallbackQuery refuses a longer text, and the press then shows no feedback at all.
TOAST_LIMIT = 200
ELLIPSIS = "…"
SEPARATOR = " · "
# Fixed English names: strftime("%b") depends on the server locale.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# A longer reject reason is cut (E32): the field could hold a whole Telegram message, but a reason is read at a glance.
REASON_LIMIT = 1000
BUTTON_LABELS = {"A": "✅ Approve", "R": "❌ Reject"}
OPEN_LABEL = "Open in ERPNext ↗"


@dataclass(frozen=True)
class ServiceLine:
	service: str
	access_level: str


@dataclass(frozen=True)
class RequestView:
	"""What the message shows about a request: display values, not ids."""

	name: str
	employee_name: str
	requested_by: str
	request_type: str
	needed_by: date
	services: tuple[ServiceLine, ...]
	designation: str = ""
	department: str = ""
	project: str = ""
	justification: str = ""


@dataclass(frozen=True)
class RenderedMessage:
	text: str
	reply_markup: dict


def render(
	view: RequestView,
	*,
	round_no: int,
	actions: Sequence[str] = (),
	status: str | None = None,
	form_url: str | None = None,
	reminder: bool = False,
) -> RenderedMessage:
	"""Render the message for its recipient.

	actions: codes of the decisions the recipient can still take, empty once the request is decided.
	status: a status line from the functions below, shown under the request.
	reminder: the message is the approver's reminder (Q8), sent as a reply to the round's message.
	"""
	header = f"⏰ Reminder: access request {view.name}" if reminder else f"🔐 Access request {view.name}"
	tail = f"\n\n{status}" if status else ""
	budget = TEXT_LIMIT - _units(f"{header}\n\n{tail}")
	body = _fit_body(_body_lines(view), view.justification.strip(), budget)
	text = f"<b>{_escape(header)}</b>\n\n{_escape(body)}{_escape(tail)}"
	return RenderedMessage(text, _keyboard(view.name, round_no, actions, form_url))


# Status lines are plain text: render() escapes them, and toasts (plain text) reuse them.


def approved(by: str, at: datetime, *, by_recipient: bool = False, in_erpnext: bool = False) -> str:
	return f"✅ Approved{_where(in_erpnext)} by {_who(by, by_recipient)}{SEPARATOR}{format_datetime(at)}"


def rejected(by: str, at: datetime, *, by_recipient: bool = False, in_erpnext: bool = False) -> str:
	line = f"❌ Rejected{_where(in_erpnext)} by {_who(by, by_recipient)}{SEPARATOR}{format_datetime(at)}"
	# Only the person who rejected may add a reason (PLAN 2.10), so only they get the hint.
	return f"{line}. Reply to this message to add a reason (optional)." if by_recipient else line


def cancelled(at: datetime, by: str = "the requester") -> str:
	return f"🚫 Cancelled by {by}{SEPARATOR}{format_datetime(at)}"


def replaced(by_request: str) -> str:
	return f"🚫 Cancelled, replaced by {by_request}"


def expired(expires_at: datetime) -> str:
	return f"⌛ Expired, not decided before {format_datetime(expires_at)}"


def reassigned(to: str) -> str:
	return f"↪️ Reassigned to {to}"


def waiting(expires_at: datetime) -> str:
	"""The reminder's line while the request waits for its recipient."""
	return f"⏳ Waiting for your decision until {format_datetime(expires_at)}"


def toast(text: str) -> str:
	"""The answer to a button press, clipped to Telegram's limit."""
	return _clip(text, TOAST_LIMIT)


def reason(text: str) -> tuple[str, bool]:
	"""A reject reason from a Telegram reply as it is stored (E32): trimmed and cut to REASON_LIMIT, and whether
	it was cut. Plain text: the reply's formatting entities are not passed on."""
	text = text.strip()
	kept = _clip(text, REASON_LIMIT)
	return kept, kept != text


def format_date(value: date) -> str:
	return f"{value.day:02d} {MONTHS[value.month - 1]} {value.year}"


def format_datetime(value: datetime) -> str:
	return f"{format_date(value)} {value.hour:02d}:{value.minute:02d}"


def _body_lines(view: RequestView) -> list[str]:
	employee = view.employee_name
	if view.designation:
		employee += f", {view.designation}"
	if view.department:
		employee += f" ({view.department})"
	request_type = view.request_type
	if view.project:
		request_type += f"{SEPARATOR}Project: {view.project}"
	return [
		f"Employee: {employee}",
		f"Requested by: {view.requested_by}",
		f"Type: {request_type}",
		"Services:",
		*(f" • {line.service}: {line.access_level}" for line in view.services),
		f"Needed by: {format_date(view.needed_by)}",
	]


def _fit_body(lines: list[str], reason: str, budget: int) -> str:
	"""Join the body within budget: shorten the reason first, then cut the body itself."""
	body = "\n".join(lines)
	if not reason:
		return _clip(body, budget)
	prefix = f"{body}\nReason: "
	room = budget - _units(prefix)
	if room >= _units(f"x{ELLIPSIS}"):
		return prefix + _clip(reason, room)
	return _clip(body, budget)


def _clip(text: str, limit: int) -> str:
	if _units(text) <= limit:
		return text
	room = limit - _units(ELLIPSIS)
	if room < 0:
		return ""
	kept = []
	for char in text:
		room -= _units(char)
		if room < 0:
			break
		kept.append(char)
	return "".join(kept).rstrip() + ELLIPSIS


def _keyboard(request: str, round_no: int, actions: Sequence[str], form_url: str | None) -> dict:
	rows = []
	buttons = []
	for action in actions:
		data = callback_data.encode(request, round_no, action)
		buttons.append({"text": BUTTON_LABELS[action], "callback_data": data})
	if buttons:
		rows.append(buttons)
	if form_url:
		rows.append([{"text": OPEN_LABEL, "url": form_url}])
	return {"inline_keyboard": rows}


def _who(name: str, by_recipient: bool) -> str:
	return "you" if by_recipient else name


def _where(in_erpnext: bool) -> str:
	return " in ERPNext" if in_erpnext else ""


def _escape(text: str) -> str:
	# Telegram HTML needs only <, > and & escaped outside tags.
	return html.escape(text, quote=False)


def _units(text: str) -> int:
	return len(text.encode("utf-16-le", "surrogatepass")) // 2
