from unittest import TestCase

from welcome_aboard.core.inbound import (
	Press,
	PressedRow,
	pressed_round,
	problem,
	reason_problem,
	related,
	target,
)

APPROVER, OLD_APPROVER, STRANGER = "manager-a", "manager-b", "employee-a"
CHATS = {APPROVER: "100", OLD_APPROVER: "200", STRANGER: "300"}


def press(user, chat=None, named="ACR-1"):
	return Press(user, CHATS[user], chat or CHATS[user], named)


class TestTarget(TestCase):
	def test_the_pressed_message_names_the_request(self):
		self.assertEqual(target(press(APPROVER, named="ACR-2"), PressedRow("ACR-1", APPROVER, 1)), "ACR-1")

	def test_an_orphan_uses_the_callback_data(self):
		self.assertEqual(target(press(APPROVER, named="ACR-2"), None), "ACR-2")


class TestPressedRound(TestCase):
	def test_the_pressed_message_decides_the_round(self):
		# Forged callback data cannot make a round-1 message speak for round 2.
		self.assertEqual(pressed_round(PressedRow("ACR-1", OLD_APPROVER, 1), 2), 1)

	def test_an_orphan_has_only_the_callback_round(self):
		self.assertEqual(pressed_round(None, 2), 2)


class TestProblem(TestCase):
	def test_current_approver_on_their_message(self):
		self.assertIsNone(problem(press(APPROVER), PressedRow("ACR-1", APPROVER, 1), APPROVER))

	def test_earlier_recipient_may_press_to_learn_the_state(self):
		# Reassigned away: the old message was sent to them, so the press goes on to the outdated check (E4).
		self.assertIsNone(problem(press(OLD_APPROVER), PressedRow("ACR-1", OLD_APPROVER, 1), APPROVER))

	def test_current_approver_on_a_message_sent_to_someone_else(self):
		self.assertIsNone(problem(press(APPROVER), PressedRow("ACR-1", OLD_APPROVER, 1), APPROVER))

	def test_stranger_is_refused(self):
		self.assertIsNotNone(problem(press(STRANGER), PressedRow("ACR-1", APPROVER, 1), APPROVER))

	def test_recipient_pressing_outside_their_linked_chat_is_refused(self):
		self.assertIsNotNone(
			problem(press(APPROVER, chat=CHATS[STRANGER]), PressedRow("ACR-1", APPROVER, 1), APPROVER)
		)

	def test_data_naming_another_request_is_refused(self):
		# E21: even the approver cannot steer a press to another request.
		self.assertIsNotNone(
			problem(press(APPROVER, named="ACR-2"), PressedRow("ACR-1", APPROVER, 1), APPROVER)
		)

	def test_stranger_with_forged_data_gets_the_same_refusal(self):
		row = PressedRow("ACR-1", APPROVER, 1)
		self.assertEqual(
			problem(press(STRANGER, named="ACR-2"), row, APPROVER), problem(press(STRANGER), row, APPROVER)
		)

	def test_orphan_only_for_the_current_approver_in_their_chat(self):
		self.assertIsNone(problem(press(APPROVER), None, APPROVER))
		self.assertIsNotNone(problem(press(OLD_APPROVER), None, APPROVER))
		self.assertIsNotNone(problem(press(STRANGER), None, APPROVER))
		self.assertIsNotNone(problem(press(APPROVER, chat=CHATS[STRANGER]), None, APPROVER))


class TestRelated(TestCase):
	def test_a_press_on_one_of_its_messages_is_related(self):
		self.assertTrue(related(press(STRANGER), PressedRow("ACR-1", APPROVER, 1), APPROVER))

	def test_the_current_approver_is_related_even_without_a_message(self):
		self.assertTrue(related(press(APPROVER), None, APPROVER))

	def test_a_stranger_naming_the_request_without_a_message_is_not(self):
		self.assertFalse(related(press(STRANGER), None, APPROVER))
		self.assertFalse(related(press(OLD_APPROVER), None, APPROVER))


class TestReasonProblem(TestCase):
	def test_the_person_who_rejected_in_their_chat(self):
		self.assertIsNone(reason_problem(APPROVER, CHATS[APPROVER], CHATS[APPROVER], True, True, APPROVER))

	def test_every_other_case_gets_the_same_refusal(self):
		refusal = reason_problem(STRANGER, CHATS[STRANGER], CHATS[STRANGER], True, True, APPROVER)
		self.assertIsNotNone(refusal)
		cases = {
			"not the person who rejected": (
				OLD_APPROVER,
				CHATS[OLD_APPROVER],
				CHATS[OLD_APPROVER],
				True,
				True,
				APPROVER,
			),
			"outside their linked chat": (APPROVER, CHATS[APPROVER], CHATS[STRANGER], True, True, APPROVER),
			"disabled since the rejection": (
				APPROVER,
				CHATS[APPROVER],
				CHATS[APPROVER],
				False,
				True,
				APPROVER,
			),
			"approved, not rejected": (APPROVER, CHATS[APPROVER], CHATS[APPROVER], True, False, APPROVER),
			"still pending, nobody decided": (APPROVER, CHATS[APPROVER], CHATS[APPROVER], True, False, None),
		}
		for label, args in cases.items():
			with self.subTest(label):
				self.assertEqual(reason_problem(*args), refusal)
