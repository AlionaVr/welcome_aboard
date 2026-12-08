import html
import re
from dataclasses import replace
from datetime import date, datetime
from unittest import TestCase

from welcome_aboard.core import message
from welcome_aboard.core.message import RequestView, ServiceLine, render

URL = "https://erp.example.com/app/access-request/ACR-2026-00012"
AT = datetime(2026, 12, 3, 14, 5)

# The example message of PLAN 3.4.
VIEW = RequestView(
	name="ACR-2026-00012",
	employee_name="Ivan Petrov",
	designation="QA Engineer",
	department="Mobile",
	requested_by="Anna Smirnova",
	request_type="New hire",
	project="Phoenix",
	services=(
		ServiceLine("Jira", "Write"),
		ServiceLine("GitLab", "Write"),
		ServiceLine("Test environment", "Read"),
	),
	needed_by=date(2026, 12, 10),
	justification="Joins the Phoenix team on Monday",
)

EXPECTED_TEXT = """<b>🔐 Access request ACR-2026-00012</b>

Employee: Ivan Petrov, QA Engineer (Mobile)
Requested by: Anna Smirnova
Type: New hire · Project: Phoenix
Services:
 • Jira: Write
 • GitLab: Write
 • Test environment: Read
Needed by: 10 Dec 2026
Reason: Joins the Phoenix team on Monday"""


def visible(text: str) -> str:
	"""What Telegram shows: the text after HTML entity parsing."""
	return html.unescape(re.sub(r"</?b>", "", text))


def units(text: str) -> int:
	return len(text.encode("utf-16-le", "surrogatepass")) // 2


class TestRender(TestCase):
	def test_new_request_matches_the_plan_template(self):
		result = render(VIEW, round_no=1, actions=("A", "R"), form_url=URL)
		self.assertEqual(result.text, EXPECTED_TEXT)
		self.assertEqual(
			result.reply_markup,
			{
				"inline_keyboard": [
					[
						{"text": "✅ Approve", "callback_data": "wa|ACR-2026-00012|1|A"},
						{"text": "❌ Reject", "callback_data": "wa|ACR-2026-00012|1|R"},
					],
					[{"text": "Open in ERPNext ↗", "url": URL}],
				]
			},
		)

	def test_decided_message_keeps_only_the_url_button(self):
		status = message.approved("Maria Ivanova", AT, by_recipient=True)
		result = render(VIEW, round_no=1, status=status, form_url=URL)
		self.assertEqual(result.text, EXPECTED_TEXT + "\n\n✅ Approved by you · 03 Dec 2026 14:05")
		self.assertEqual(
			result.reply_markup, {"inline_keyboard": [[{"text": "Open in ERPNext ↗", "url": URL}]]}
		)

	def test_reminder_has_its_own_header_and_the_same_buttons(self):
		status = message.waiting(AT)
		result = render(VIEW, round_no=1, actions=("A", "R"), status=status, form_url=URL, reminder=True)
		header = "<b>⏰ Reminder: access request ACR-2026-00012</b>"
		self.assertEqual(result.text, f"{header}{EXPECTED_TEXT.split('</b>', 1)[1]}\n\n{status}")
		self.assertEqual(
			result.reply_markup, render(VIEW, round_no=1, actions=("A", "R"), form_url=URL).reply_markup
		)

	def test_buttons_carry_the_round(self):
		result = render(VIEW, round_no=3, actions=("R",))
		self.assertEqual(
			result.reply_markup,
			{"inline_keyboard": [[{"text": "❌ Reject", "callback_data": "wa|ACR-2026-00012|3|R"}]]},
		)

	def test_unknown_action_is_refused(self):
		with self.assertRaises(ValueError):
			render(VIEW, round_no=1, actions=("X",))

	def test_optional_fields_are_left_out(self):
		view = replace(VIEW, designation="", department="", project="", justification="  ")
		text = render(view, round_no=1).text
		self.assertIn("\nEmployee: Ivan Petrov\n", text)
		self.assertIn("\nType: New hire\n", text)
		self.assertNotIn("Reason", text)
		self.assertTrue(text.endswith("Needed by: 10 Dec 2026"))


class TestEscaping(TestCase):
	def test_user_text_is_escaped(self):
		view = replace(
			VIEW,
			employee_name="A&B <x>",
			project="P<1>",
			services=(ServiceLine("Git&Lab", "Write"),),
			justification="R&D <b>urgent</b> > now",
		)
		text = render(view, round_no=1, status=message.reassigned("<admin> & co")).text
		self.assertIn("Employee: A&amp;B &lt;x&gt;, QA Engineer (Mobile)", text)
		self.assertIn("Project: P&lt;1&gt;", text)
		self.assertIn(" • Git&amp;Lab: Write", text)
		self.assertIn("Reason: R&amp;D &lt;b&gt;urgent&lt;/b&gt; &gt; now", text)
		self.assertIn("↪️ Reassigned to &lt;admin&gt; &amp; co", text)
		# The header's bold tags are the only tags Telegram will see.
		self.assertEqual(re.findall(r"<[^>]*>", text), ["<b>", "</b>"])


class TestLengthLimit(TestCase):
	def assert_fits(self, text: str, status: str):
		shown = visible(text)
		self.assertLessEqual(units(shown), message.TEXT_LIMIT)
		self.assertTrue(shown.startswith("🔐 Access request ACR-2026-00012\n\n"))
		self.assertTrue(shown.endswith("\n\n" + status))

	def test_long_reason_is_cut_to_the_limit(self):
		status = message.rejected("you", AT, by_recipient=True)
		text = render(replace(VIEW, justification="x" * 10_000), round_no=1, status=status).text
		self.assert_fits(text, status)
		self.assertIn("x…\n\n", visible(text))
		self.assertEqual(units(visible(text)), message.TEXT_LIMIT)

	def test_limit_counts_text_after_entity_parsing(self):
		status = message.expired(AT)
		text = render(replace(VIEW, justification="&" * 5_000), round_no=1, status=status).text
		self.assertGreater(len(text), message.TEXT_LIMIT)  # escaped HTML is longer than what is shown
		self.assert_fits(text, status)
		# No entity is cut in half: every & starts a complete entity.
		self.assertEqual(re.findall(r"&(?!amp;|lt;|gt;)", text), [])

	def test_emoji_count_as_two_units(self):
		status = message.cancelled(AT)
		text = render(replace(VIEW, justification="😀" * 3_000), round_no=1, status=status).text
		self.assert_fits(text, status)

	def test_huge_service_list_keeps_header_and_status(self):
		services = tuple(ServiceLine(f"Service {i}", "Write") for i in range(500))
		status = message.replaced("ACR-2026-00012-1")
		text = render(replace(VIEW, services=services), round_no=1, status=status).text
		self.assert_fits(text, status)
		self.assertNotIn("Reason:", text)


class TestStatusLines(TestCase):
	def test_status_lines(self):
		cases = [
			(message.approved("Maria Ivanova", AT), "✅ Approved by Maria Ivanova · 03 Dec 2026 14:05"),
			(message.approved("Maria", AT, by_recipient=True), "✅ Approved by you · 03 Dec 2026 14:05"),
			(
				message.approved("Maria Ivanova", AT, in_erpnext=True),
				"✅ Approved in ERPNext by Maria Ivanova · 03 Dec 2026 14:05",
			),
			(message.rejected("Maria Ivanova", AT), "❌ Rejected by Maria Ivanova · 03 Dec 2026 14:05"),
			(
				message.rejected("Maria", AT, by_recipient=True),
				"❌ Rejected by you · 03 Dec 2026 14:05. Reply to this message to add a reason (optional).",
			),
			(
				message.rejected("Maria", AT, by_recipient=True, in_erpnext=True),
				"❌ Rejected in ERPNext by you · 03 Dec 2026 14:05. "
				"Reply to this message to add a reason (optional).",
			),
			(message.cancelled(AT), "🚫 Cancelled by the requester · 03 Dec 2026 14:05"),
			(message.cancelled(AT, by="Olga Admin"), "🚫 Cancelled by Olga Admin · 03 Dec 2026 14:05"),
			(message.replaced("ACR-2026-00012-1"), "🚫 Cancelled, replaced by ACR-2026-00012-1"),
			(
				message.expired(datetime(2026, 12, 6, 9, 30)),
				"⌛ Expired, not decided before 06 Dec 2026 09:30",
			),
			(message.reassigned("Petr Sidorov"), "↪️ Reassigned to Petr Sidorov"),
			(
				message.waiting(datetime(2026, 12, 6, 9, 30)),
				"⏳ Waiting for your decision until 06 Dec 2026 09:30",
			),
		]
		for actual, expected in cases:
			with self.subTest(expected=expected):
				self.assertEqual(actual, expected)

	def test_dates_do_not_depend_on_the_locale(self):
		self.assertEqual(message.format_date(date(2027, 1, 5)), "05 Jan 2027")
		self.assertEqual(message.format_datetime(datetime(2026, 5, 31, 0, 0)), "31 May 2026 00:00")


class TestToast(TestCase):
	def test_short_toast_is_unchanged(self):
		self.assertEqual(message.toast("Approved ✅"), "Approved ✅")

	def test_long_status_line_is_clipped_to_the_limit(self):
		line = message.rejected("A" * 300, AT)
		clipped = message.toast(line)
		self.assertTrue(clipped.startswith("❌ Rejected by AAA"))
		self.assertTrue(clipped.endswith(message.ELLIPSIS))
		self.assertLessEqual(message._units(clipped), message.TOAST_LIMIT)

	def test_limit_counts_utf16_units(self):
		clipped = message.toast("😀" * 150)  # 300 UTF-16 units
		self.assertLessEqual(message._units(clipped), message.TOAST_LIMIT)
		self.assertEqual(set(clipped[:-1]), {"😀"})  # whole emoji only, then the ellipsis


class TestReason(TestCase):
	def test_a_reply_is_stored_trimmed(self):
		self.assertEqual(message.reason("  No budget for Q1 \n"), ("No budget for Q1", False))

	def test_a_reason_at_the_limit_is_kept_whole(self):
		text = "x" * message.REASON_LIMIT
		self.assertEqual(message.reason(text), (text, False))

	def test_a_longer_reason_is_cut_to_the_limit(self):
		kept, shortened = message.reason("x" * 4096)
		self.assertTrue(shortened)
		self.assertEqual(units(kept), message.REASON_LIMIT)
		self.assertTrue(kept.endswith("x…"))

	def test_a_blank_reply_is_empty(self):
		self.assertEqual(message.reason(" \n "), ("", False))
