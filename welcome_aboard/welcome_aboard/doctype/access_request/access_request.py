# Copyright (c) 2026, AlionaVr and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from welcome_aboard.approval import transitions
from welcome_aboard.approval.permissions import check_amend, check_amended_from_kept
from welcome_aboard.approval.rounds import sync_todo
from welcome_aboard.telegram import outbox


class AccessRequest(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from welcome_aboard.welcome_aboard.doctype.access_request_item.access_request_item import (
			AccessRequestItem,
		)

		amended_from: DF.Link | None
		approver: DF.Link | None
		approver_name: DF.Data | None
		decided_at: DF.Datetime | None
		decided_by: DF.Link | None
		decision_channel: DF.Literal["", "Telegram", "ERPNext", "System"]
		decision_comment: DF.SmallText | None
		decision_hours: DF.Float
		department: DF.Link | None
		designation: DF.Link | None
		employee: DF.Link
		employee_name: DF.Data | None
		expires_at: DF.Datetime | None
		first_submitted_at: DF.Datetime | None
		justification: DF.SmallText | None
		needed_by: DF.Date
		notification_round: DF.Int
		project: DF.Link | None
		request_type: DF.Literal["New hire", "Project transfer", "Additional access"]
		services: DF.Table[AccessRequestItem]
		submitted_at: DF.Datetime | None
		workflow_state: DF.Link | None
	# end: auto-generated types

	@property
	def telegram_status(self):
		# Virtual field: computed from the outbox when the form loads, never stored.
		return outbox.status_text(self)

	def before_insert(self):
		check_amend(self)

	def validate(self):
		check_amended_from_kept(self)
		self.validate_unique_services()
		transitions.validate_draft_state(self)

	def before_submit(self):
		transitions.process(self)

	def before_update_after_submit(self):
		transitions.process(self)

	def before_cancel(self):
		transitions.process(self)

	def on_submit(self):
		sync_todo(self)

	def on_update_after_submit(self):
		sync_todo(self)

	def on_cancel(self):
		sync_todo(self)

	def validate_unique_services(self):
		# One row per service keeps the decision unambiguous and the Telegram message short.
		seen = set()
		for row in self.services:
			if row.service in seen:
				frappe.throw(
					_("Row {0}: {1} is already in the request. Add each service once.").format(
						row.idx, frappe.bold(row.service)
					)
				)
			seen.add(row.service)
