"""One owner per rule (PLAN 2.10): who may change a request's state, and what each change writes.

Frappe v15 has no transition hook, checks only role and condition on a plain save, and skips the workflow on
cancel, so the controller calls `process` from before_submit, before_update_after_submit and before_cancel:
desk buttons, REST saves, the Telegram decision and the scheduler all pass through it.
"""

import frappe
from frappe import _
from frappe.model.workflow import run_workflow_transition
from frappe.utils import get_datetime, get_link_to_form, getdate, now_datetime, strip_html

from welcome_aboard.approval.approver import approver_problem
from welcome_aboard.approval.permissions import ADMIN_ROLE
from welcome_aboard.approval.rounds import start_round
from welcome_aboard.approval.states import APPROVED, CANCELLED, DRAFT, EXPIRED, PENDING, REJECTED
from welcome_aboard.telegram.outbox import request_sync

# (from, to) -> action, as in the Workflow; a save or cancel may not jump anywhere else.
ACTIONS = {
	(PENDING, APPROVED): "Approve",
	(PENDING, REJECTED): "Reject",
	(PENDING, EXPIRED): "Expire",
	(PENDING, CANCELLED): "Cancel",
	(EXPIRED, PENDING): "Resubmit",
	(EXPIRED, CANCELLED): "Cancel",
}
# Values an amended copy may carry over from its original; a submitted request starts without them.
RESET_ON_SUBMIT = (
	"notification_round",
	"first_submitted_at",
	"decided_by",
	"decided_at",
	"decision_channel",
	"decision_hours",
	"decision_comment",
)
SAVEPOINT = "wa_transition"


class TransitionNotAllowed(frappe.ValidationError):
	pass


class Outdated(TransitionNotAllowed):
	"""The call names a round or a state that is over (PLAN 3.4 `outdated`)."""


class Unrelated(TransitionNotAllowed):
	"""A refusal that concerns nobody on the request, such as a forged press naming it: logged by the app,
	not in the request's history."""


def validate_draft_state(doc) -> None:
	"""From `validate`: a draft only becomes Pending through Submit, never through a saved state value."""
	if doc.docstatus == 0 and doc.workflow_state not in (None, "", DRAFT):
		frappe.throw(_("Submit the request instead of setting its state."), TransitionNotAllowed)


def process(doc) -> None:
	"""From before_submit, before_update_after_submit and before_cancel: check the change, then write it."""
	user = frappe.session.user
	action = action_of(doc)
	if action:
		validate_transition(doc, action, user)
	apply_state_change(doc, action, user)


def action_of(doc) -> str | None:
	"""The transition this save makes; Reassign when `reassign` asked for it; None if nothing happens."""
	# A submit outside apply_workflow gets its state only after before_submit (v15), so the action decides.
	if doc._action == "submit":
		return "Submit"
	before = doc.get_doc_before_save()
	old = before.workflow_state if before else None
	# A REST cancel leaves the state as it was (v15 skips the workflow on cancel), so the target is implied.
	new = CANCELLED if doc._action == "cancel" else doc.workflow_state
	if old == new and doc._action != "cancel":
		# Reassign changes no state: only `reassign` sets the flag, so a plain save cannot start a round (R1).
		return "Reassign" if doc.flags.wa_reassign_to else None
	if (old, new) not in ACTIONS:
		frappe.throw(_("A request cannot move from {0} to {1}.").format(old, new), TransitionNotAllowed)
	return ACTIONS[old, new]


def validate_transition(doc, action: str, user: str) -> None:
	"""Refuse `action` by `user` unless the rules of PLAN 2.3 and 2.6 allow it. Writes nothing."""
	if action in ("Submit", "Resubmit"):
		if user != doc.owner and (action == "Submit" or not is_admin(user)):
			refuse(_("Only the requester can submit this request."))
		if getdate(doc.needed_by) < getdate():
			refuse(_("Needed By is in the past. Cancel the request and amend it with a new date."))
		check_still_valid(doc)
		warn_duplicates(doc)
	elif action in ("Approve", "Reject"):
		# The stored approver: one save cannot both name an approver and decide.
		if user != doc.get_doc_before_save().approver:
			refuse(_("Only the current approver can approve or reject this request."))
		if problem := approver_problem(user, doc):
			refuse(_("You cannot decide this request: {0}.").format(problem))
		check_still_valid(doc)
	elif action == "Cancel":
		if user != doc.owner and not is_admin(user):
			refuse(_("Only the requester or an Access Admin can cancel this request."))
		# v15 runs no validation on cancel, so this keeps a cancel from rewriting the request.
		doc.validate_update_after_submit()
	elif action == "Expire":
		if not doc.expires_at or get_datetime(doc.expires_at) > now_datetime():
			refuse(_("The request has not expired yet."))
	elif action == "Reassign":
		check_reassign(doc, user)
		chosen = doc.flags.wa_reassign_to
		if chosen == user:
			refuse(_("You cannot make yourself the approver."))
		if chosen == doc.get_doc_before_save().approver:
			refuse(_("{0} already decides this request.").format(doc.approver_name or doc.approver))


def check_reassign(doc, user: str) -> None:
	"""Whether `user` may reassign `doc` at all, whoever the new approver (2.3, 2.6); the new approver is checked by
	`start_round` like any other."""
	if not is_admin(user):
		refuse(_("Only an Access Admin can reassign a request."))
	# The requester cannot choose the approver (2.6), and neither can the employee the access is for.
	if user in (doc.owner, frappe.db.get_value("Employee", doc.employee, "user_id")):
		refuse(_("You cannot reassign a request that you filed or that is for you."))
	if doc.workflow_state != PENDING:
		refuse(_("Only a request that waits for a decision can be reassigned."))
	if getdate(doc.needed_by) < getdate():
		refuse(_("Needed By is in the past. Cancel the request and amend it with a new date."))


def apply_state_change(doc, action: str | None, user: str) -> None:
	"""Every field write a transition causes. Runs after Frappe resets the fields the user cannot write."""
	if action == "Submit":
		fresh = frappe.new_doc(doc.doctype, as_dict=True)
		doc.update({field: fresh.get(field) for field in RESET_ON_SUBMIT})
	if action in ("Submit", "Resubmit"):
		start_round(doc)
	elif action == "Reassign":
		start_round(doc, doc.flags.wa_reassign_to)  # checks the new approver like any other (2.5)
	elif action in ("Approve", "Reject"):
		doc.decided_by = user
		doc.decided_at = now_datetime()
		doc.decision_channel = frappe.flags.get("wa_channel") or "ERPNext"
		elapsed = doc.decided_at - get_datetime(doc.first_submitted_at)
		doc.decision_hours = round(elapsed.total_seconds() / 3600, 2)
	elif action == "Cancel":
		# A REST cancel skips the workflow (v15 runs no validation on cancel), so the state is set here.
		doc.workflow_state = CANCELLED
	if action != "Submit":  # Submit has just cleared the comment
		guard_decision_comment(doc, user)
	if action:
		# The Telegram messages follow the new state; an amendment replaces its original (E17).
		request_sync(doc.name, submitted=action == "Submit", round_ended=doc.flags.wa_round_ended)
		if action == "Submit" and doc.amended_from:
			request_sync(doc.amended_from)


def guard_decision_comment(doc, user: str) -> None:
	before = doc.get_doc_before_save()
	if (doc.decision_comment or None) == ((before.decision_comment if before else None) or None):
		return
	if doc.workflow_state != REJECTED or (user != doc.decided_by and not is_admin(user)):
		refuse(_("Only the person who rejected the request, or an Access Admin, can add a reject reason."))


def check_still_valid(doc) -> None:
	"""E26: the employee must still be active and every service enabled."""
	if frappe.db.get_value("Employee", doc.employee, "status") != "Active":
		refuse(_("{0} is no longer an active employee.").format(doc.employee_name or doc.employee))
	disabled = [
		row.service for row in doc.services if frappe.db.get_value("Access Service", row.service, "disabled")
	]
	if disabled:
		refuse(_("These services are disabled: {0}.").format(", ".join(disabled)))


def warn_duplicates(doc) -> None:
	"""E27: a warning, not a block: another pending request already asks for one of these services."""
	pending = frappe.get_all(
		"Access Request",
		filters={
			"employee": doc.employee,
			"docstatus": 1,
			"workflow_state": PENDING,
			"name": ("!=", doc.name),
		},
		pluck="name",
	)
	if not pending:
		return
	rows = frappe.get_all(
		"Access Request Item",
		filters={
			"parenttype": "Access Request",
			"parent": ("in", pending),
			"service": ("in", [row.service for row in doc.services]),
		},
		fields=["parent", "service"],
		order_by="parent",
	)
	if rows:
		# A request the user cannot open is not linked.
		visible = set(frappe.get_list("Access Request", filters={"name": ("in", pending)}, pluck="name"))
		hidden = _("another person's request")
		found = ", ".join(
			f"{row.service} ({get_link_to_form('Access Request', row.parent) if row.parent in visible else hidden})"
			for row in rows
		)
		frappe.msgprint(
			_("{0} already has pending requests for the same services: {1}").format(
				doc.employee_name or doc.employee, found
			),
			title=_("Possible duplicate"),
			indicator="orange",
		)


def transition(name: str, action: str, user: str, channel: str, check=None, change=None) -> dict:
	"""Apply `action` to request `name` as `user` under a row lock; a refusal changes nothing.

	For the decide API, the reject reason and the expiry job. `check(doc)` may raise TransitionNotAllowed or
	Outdated after the fresh read. `change(doc)` replaces the workflow transition for a save that changes no
	state (the reject reason, PLAN 2.10) and returns the saved document. Returns {"status": "ok", "state": ...}
	or {"status": "not_allowed" or "outdated", "message": ...}, never an HTTP 500.
	"""
	session_user = frappe.session.user
	frappe.db.savepoint(SAVEPOINT)
	try:
		frappe.set_user(user)
		frappe.flags.wa_channel = channel
		doc = frappe.get_doc("Access Request", name, for_update=True)
		if check:
			check(doc)
		doc = change(doc) if change else run_workflow_transition(doc, action)
	except (frappe.ValidationError, frappe.PermissionError) as e:
		frappe.db.rollback(save_point=SAVEPOINT)
		# A PermissionError carries its text only in the message log.
		shown = " ".join(m.get("message", "") for m in frappe.local.message_log if isinstance(m, dict))
		frappe.local.message_log = []
		message = strip_html(str(e) or shown) or _("Not allowed")
		# Logged after the rollback, so the refusal stays in the history; a missing request has none.
		if isinstance(e, Unrelated):
			frappe.logger("welcome_aboard").warning(
				f"{action} on {name} by {user} via {channel} refused: {message}"
			)
		elif frappe.db.exists("Access Request", name):
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Info",
					"reference_doctype": "Access Request",
					"reference_name": name,
					"content": _("{0} by {1} via {2} refused: {3}").format(action, user, channel, message),
				}
			).insert(ignore_permissions=True)  # a system note; the refused user may not be allowed to comment
		return {"status": "outdated" if isinstance(e, Outdated) else "not_allowed", "message": message}
	finally:
		frappe.flags.wa_channel = None
		frappe.set_user(session_user)
	return {"status": "ok", "state": doc.workflow_state}


def refuse(message: str) -> None:
	frappe.throw(message, TransitionNotAllowed, title=_("Not allowed"))


def is_admin(user: str) -> bool:
	return ADMIN_ROLE in frappe.get_roles(user)
