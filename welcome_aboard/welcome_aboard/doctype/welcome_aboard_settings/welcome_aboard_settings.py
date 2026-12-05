# Copyright (c) 2026, AlionaVr and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from welcome_aboard.approval.approver import approver_problem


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

	def validate(self):
		if self.default_approver and (problem := approver_problem(self.default_approver)):
			frappe.throw(problem, title=_("Default Approver"))
		for fieldname in ("approval_timeout", "reminder_delay"):
			if flt(self.get(fieldname)) <= 0:
				frappe.throw(_("{0} must be longer than zero.").format(self.meta.get_label(fieldname)))
		if cint(self.max_delivery_attempts) < 1:
			frappe.throw(_("{0} must be at least 1.").format(self.meta.get_label("max_delivery_attempts")))
