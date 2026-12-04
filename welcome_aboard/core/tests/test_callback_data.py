from unittest import TestCase

from welcome_aboard.core.callback_data import MAX_BYTES, CallbackData, decode, encode

# Bytes of "wa||1|A": everything except the request name for a one-digit round.
FRAME = len("wa||1|A")


class TestEncode(TestCase):
	def test_plan_example_is_21_bytes(self):
		data = encode("ACR-2026-00012", 1, "A")
		self.assertEqual(data, "wa|ACR-2026-00012|1|A")
		self.assertEqual(len(data.encode()), 21)

	def test_round_trip(self):
		for request, round_no, action in [("ACR-2026-00012", 1, "A"), ("ACR-2026-00012-1", 12, "R")]:
			with self.subTest(request=request, round_no=round_no, action=action):
				self.assertEqual(
					decode(encode(request, round_no, action)), CallbackData(request, round_no, action)
				)

	def test_exactly_64_bytes_is_allowed(self):
		data = encode("X" * (MAX_BYTES - FRAME), 1, "A")
		self.assertEqual(len(data.encode()), MAX_BYTES)

	def test_over_64_bytes_is_refused(self):
		with self.assertRaisesRegex(ValueError, "65 bytes"):
			encode("X" * (MAX_BYTES - FRAME + 1), 1, "A")

	def test_limit_counts_utf8_bytes_not_characters(self):
		request = "\u0416" * 29  # 29 characters, 58 bytes: 65 bytes in total
		with self.assertRaisesRegex(ValueError, "65 bytes"):
			encode(request, 1, "A")

	def test_invalid_arguments_are_refused(self):
		cases = [
			("", 1, "A"),
			("ACR|1", 1, "A"),
			("ACR", 0, "A"),
			("ACR", -1, "A"),
			("ACR", True, "A"),
			("ACR", "1", "A"),
			("ACR", 1, "X"),
			("ACR", 1, ""),
		]
		for args in cases:
			with self.subTest(args=args), self.assertRaises(ValueError):
				encode(*args)


class TestDecode(TestCase):
	def test_workflow_action(self):
		self.assertEqual(decode("wa|ACR-2026-00012|1|A").workflow_action, "Approve")
		self.assertEqual(decode("wa|ACR-2026-00012|2|R").workflow_action, "Reject")

	def test_untrusted_input_gives_none(self):
		cases = [
			None,
			42,
			"",
			"wa",
			"wa|ACR|1",
			"wa|ACR|1|A|x",
			"xx|ACR|1|A",
			"WA|ACR|1|A",
			"wa||1|A",
			"wa|ACR|0|A",
			"wa|ACR|01|A",
			"wa|ACR|+1|A",
			"wa|ACR|-1|A",
			"wa|ACR|1.0|A",
			"wa|ACR|\u0661|A",  # Arabic-Indic digit one: isdigit() is true for it
			"wa|ACR|1|Z",
			"wa|ACR|1|a",
			"wa|ACR|1|",
			"wa|ACR|1|A\n",
			"wa|" + "X" * (MAX_BYTES - FRAME + 1) + "|1|A",
		]
		for data in cases:
			with self.subTest(data=data):
				self.assertIsNone(decode(data))

	def test_lone_surrogate_does_not_raise(self):
		self.assertEqual(decode("wa|\ud800|1|A"), CallbackData("\ud800", 1, "A"))
