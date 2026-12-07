# Copyright (c) 2026, AlionaVr and contributors
# For license information, please see license.txt

# import frappe
from frappe.model.document import Document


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
	pass
