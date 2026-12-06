# Copyright (c) 2026, AlionaVr and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class TelegramLink(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		chat_id: DF.Data | None
		telegram_user_id: DF.Data
		user: DF.Link
		username: DF.Data | None
	# end: auto-generated types

	def validate(self):
		self.telegram_user_id = (self.telegram_user_id or "").strip()
		if not self.telegram_user_id.isdecimal():
			frappe.throw(_("Telegram User ID is a number, for example 123456789."))
		# Approval messages go only to the private chat with the bot, whose id is the user's id (PLAN 2.7).
		self.chat_id = self.telegram_user_id
