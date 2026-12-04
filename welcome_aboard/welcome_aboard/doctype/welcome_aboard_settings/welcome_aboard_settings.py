# Copyright (c) 2026, AlionaVr and contributors
# For license information, please see license.txt

# import frappe
from frappe.model.document import Document


class WelcomeAboardSettings(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		activepieces_secret: DF.Password | None
		activepieces_url: DF.Data | None
		approval_timeout: DF.Duration
		bot_username: DF.Data | None
		default_approver: DF.Link | None
		max_delivery_attempts: DF.Int
		reminder_delay: DF.Duration
	# end: auto-generated types
	pass
