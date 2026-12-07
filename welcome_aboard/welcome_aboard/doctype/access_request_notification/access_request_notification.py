# Copyright (c) 2026, AlionaVr and contributors
# For license information, please see license.txt

import secrets

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class AccessRequestNotification(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		access_request: DF.Link
		approver: DF.Link | None
		attempts: DF.Int
		chat_id: DF.Data | None
		error_code: DF.Data | None
		last_error: DF.SmallText | None
		message_id: DF.Data | None
		next_attempt_at: DF.Datetime | None
		rendered_hash: DF.Data | None
		reply_to: DF.Data | None
		resync: DF.Check
		round: DF.Int
		round_status: DF.SmallText | None
		status: DF.Literal["Waiting for Link", "Queued", "Sending", "Sent", "Failed", "Dropped"]
	# end: auto-generated types

	def autoname(self):
		# Time-ordered, without a naming series: a series row is one more lock taken inside the index range a sync
		# holds, which deadlocked two syncs of neighbouring requests; a later name also keeps a request's new row
		# at the end of its own range (P5 review 1).
		self.name = f"ARN-{now_datetime():%Y%m%d-%H%M%S-%f}-{secrets.token_hex(2)}"


def on_doctype_update():
	# Telegram numbers messages per chat, so a press is found by both, and its lock stays inside that chat.
	frappe.db.add_index("Access Request Notification", ["chat_id", "message_id"])
