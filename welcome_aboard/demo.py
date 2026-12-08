"""Idempotent demo data for reviewers (PLAN 7.7): the service catalogue, demo sets of a manager and an employee, and
six weeks of request history for the dashboard.

Run: bench --site <site> execute welcome_aboard.demo.seed [--kwargs "{'sets': ['a', 'b']}"]
A rerun adds what is missing and repairs what the demo needs; it never sets passwords (they go only into the
submission message: bench --site <site> set-password <login>) and never deletes anything but the Employee User
Permissions that would hide other people's requests.

The history is filed by history-employee-1..4 and decided by history-manager: users nobody logs in as, with no
Telegram account, so nothing of it reaches a reviewer. Each request takes the real transitions, then its timestamps
move into the past; the pending ones show "Waiting for Link" like any request to an unlinked approver. The owner marks a history request: a rerun creates the past requests only when there are none
and tops up the pending ones the expiry job has closed since.
"""

import json
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from typing import NamedTuple

import frappe
from erpnext import get_default_company
from frappe.model.workflow import apply_workflow
from frappe.utils import add_days, flt, format_datetime, getdate, now_datetime

from welcome_aboard.approval import transitions
from welcome_aboard.approval.states import PENDING
from welcome_aboard.core import expiry
from welcome_aboard.telegram import outbox

SERVICES = ("Jira", "GitLab", "Email", "1C", "Test environment")
DOMAIN = "welcome-aboard.example"  # .example never receives mail
MANAGER_ROLES = ("Access Manager", "Access Approver")
EMPLOYEE_ROLES = ("Access Requester",)
# The tracker's read-only role (project repository, tracker/load_tracker.py); added when the tracker is loaded.
TRACKER_READER = "Tracker Reader"
# Login opens a user's default workspace (v15 auth.py): the dashboard for managers (T29), and for requesters a page
# with New Access Request and their list, instead of ERPNext's Home.
WORKSPACE = "Welcome Aboard"
REQUESTER_WORKSPACE = "My Access Requests"

AR = "Access Request"
HISTORY_MANAGER = "history-manager"
HISTORY_EMPLOYEES = 4
HISTORY_JOINED = "2026-09-01"
JUSTIFICATION = {
	"New hire": "Joins the team; needs the standard setup.",
	"Project transfer": "Moves to another project.",
	"Additional access": "Needed for the current tasks.",
}


class Past(NamedTuple):
	days_ago: int
	at: str  # submit time of day
	employee: int  # history-employee-<n>
	request_type: str
	services: tuple  # (service, access level) rows
	action: str  # Approve, Reject, Expire or Cancel
	hours: float = 0  # from submit to the decision or cancel
	channel: str = "Telegram"
	reason: str | None = None


class Waiting(NamedTuple):
	hours_ago: float
	employee: int
	request_type: str
	services: tuple
	needed_in: int  # days from today


# Decisions get faster week by week, so the trend chart has a story.
PAST = (
	Past(
		41,
		"09:40",
		1,
		"New hire",
		(("Jira", "Write"), ("GitLab", "Write"), ("Email", "Write")),
		"Approve",
		26.5,
	),
	Past(39, "11:15", 2, "New hire", (("Email", "Write"), ("1C", "Read")), "Approve", 30, "ERPNext"),
	Past(37, "15:05", 3, "Project transfer", (("Test environment", "Admin"),), "Expire"),
	Past(
		34,
		"10:20",
		4,
		"Additional access",
		(("1C", "Write"),),
		"Reject",
		20,
		"Telegram",
		"1C write access needs a request from the finance lead.",
	),
	Past(33, "09:05", 1, "Additional access", (("Test environment", "Write"),), "Approve", 22),
	Past(31, "14:30", 2, "Project transfer", (("Jira", "Write"), ("GitLab", "Read")), "Approve", 18),
	Past(29, "16:45", 3, "Additional access", (("GitLab", "Admin"),), "Reject", 15.5, "ERPNext"),
	Past(27, "10:00", 4, "New hire", (("Email", "Write"), ("Jira", "Read")), "Cancel", 3),
	Past(26, "09:30", 1, "Additional access", (("1C", "Read"),), "Approve", 12),
	Past(24, "13:10", 2, "Additional access", (("Test environment", "Read"),), "Expire"),
	Past(
		23,
		"11:50",
		3,
		"New hire",
		(("Jira", "Write"), ("GitLab", "Write"), ("Email", "Write"), ("Test environment", "Write")),
		"Approve",
		9.5,
	),
	Past(
		22,
		"15:20",
		4,
		"Project transfer",
		(("GitLab", "Write"),),
		"Reject",
		8,
		"Telegram",
		"Already has GitLab access through the platform group.",
	),
	Past(20, "09:15", 1, "Project transfer", (("Jira", "Admin"),), "Approve", 7),
	Past(
		19,
		"10:45",
		2,
		"New hire",
		(("Email", "Write"), ("1C", "Read"), ("Jira", "Read")),
		"Approve",
		6.5,
		"ERPNext",
	),
	Past(
		17,
		"14:00",
		3,
		"Additional access",
		(("1C", "Admin"),),
		"Reject",
		5,
		"Telegram",
		"Admin rights in 1C are only for the finance team.",
	),
	Past(16, "16:30", 4, "Additional access", (("Test environment", "Write"),), "Approve", 4.5),
	Past(15, "11:20", 1, "Additional access", (("GitLab", "Admin"),), "Approve", 5.5),
	Past(13, "09:50", 2, "Project transfer", (("Jira", "Write"), ("Test environment", "Read")), "Expire"),
	Past(12, "10:10", 3, "Additional access", (("Email", "Read"),), "Approve", 3),
	Past(10, "15:40", 4, "New hire", (("Jira", "Read"),), "Cancel", 1.5),
	Past(9, "11:00", 1, "Additional access", (("1C", "Write"),), "Reject", 2.5, "ERPNext"),
	Past(8, "13:25", 2, "Additional access", (("GitLab", "Write"),), "Approve", 2),
	Past(6, "09:35", 3, "Project transfer", (("Test environment", "Admin"), ("GitLab", "Read")), "Expire"),
	Past(5, "10:55", 4, "Additional access", (("Jira", "Write"),), "Approve", 1.5),
	Past(
		3,
		"14:15",
		1,
		"New hire",
		(("Email", "Write"), ("Jira", "Write")),
		"Reject",
		1,
		"Telegram",
		"The start date moved; please request again next month.",
	),
	Past(2, "10:30", 2, "Additional access", (("1C", "Read"),), "Approve", 0.8),
)
# At most one per requester: a requester who has one pending is not topped up.
PENDING_NOW = (
	Waiting(30, 4, "New hire", (("Jira", "Write"), ("Email", "Write")), 5),
	Waiting(12, 1, "Additional access", (("Test environment", "Write"),), 7),
	Waiting(3, 3, "Project transfer", (("GitLab", "Write"), ("Jira", "Read")), 10),
)
# Fields the seed moves into the past; the Version trail is rewritten to show their final values.
BACKDATED = ("submitted_at", "first_submitted_at", "expires_at", "decided_at", "decision_hours")
# What a request's steps write besides the request: (DocType, reference type field, reference name field).
TRAIL = (
	("Version", "ref_doctype", "docname"),
	("Comment", "reference_doctype", "reference_name"),
	("ToDo", "reference_type", "reference_name"),
	("Workflow Action", "reference_doctype", "reference_name"),
	("Energy Point Log", "reference_doctype", "reference_name"),
)


def seed(sets=("a", "b")) -> list[str]:
	changes = []
	ensure_services(changes)
	# Logins in PLAN 7.7 are names like manager-a, not emails.
	if not frappe.db.get_single_value("System Settings", "allow_login_using_user_name"):
		frappe.db.set_single_value("System Settings", "allow_login_using_user_name", 1)
		changes.append("System Settings: login with user name allowed")
	for demo_set in sets:
		ensure_set(demo_set, changes)
	ensure_history(changes)
	return changes or ["nothing to change"]


def ensure_services(changes):
	# Only adds: an admin's edits to the catalogue stay.
	for service in SERVICES:
		if not frappe.db.exists("Access Service", service):
			frappe.get_doc({"doctype": "Access Service", "service_name": service}).insert()
			changes.append(f"Access Service {service}: created")


def ensure_set(demo_set, changes):
	suffix = demo_set.upper()
	manager_roles = MANAGER_ROLES + ((TRACKER_READER,) if frappe.db.exists("Role", TRACKER_READER) else ())
	manager = ensure_user(f"manager-{demo_set}", "Manager", suffix, manager_roles, changes, loaded(WORKSPACE))
	employee = ensure_user(
		f"employee-{demo_set}", "Employee", suffix, EMPLOYEE_ROLES, changes, loaded(REQUESTER_WORKSPACE)
	)
	manager_employee = ensure_employee(manager, "Manager", suffix, None, changes)
	ensure_employee(employee, "Employee", suffix, manager_employee, changes)


def loaded(workspace) -> str | None:
	"""The workspace if its fixture is loaded, so the seed also runs on a site migrated before it existed."""
	return workspace if frappe.db.exists("Workspace", workspace) else None


def ensure_user(login, first_name, last_name, roles, changes, workspace=None) -> str:
	email = f"{login}@{DOMAIN}"
	changed = False
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.new_doc("User")
		user.update(
			{
				"email": email,
				"username": login,
				"first_name": first_name,
				"last_name": last_name,
				"send_welcome_email": 0,
			}
		)
		changes.append(f"User {login}: created")
	if not user.enabled:
		user.enabled = 1
		changed = True
		changes.append(f"User {login}: enabled")
	missing = [role for role in roles if role not in {row.role for row in user.roles}]
	for role in missing:
		user.append("roles", {"role": role})
	if missing:
		changed = True
		changes.append(f"User {login}: roles {', '.join(missing)} added")
	if workspace and user.default_workspace != workspace:
		user.default_workspace = workspace
		changed = True
		changes.append(f"User {login}: default workspace {workspace}")
	if user.is_new() or changed:
		user.save()  # creates the user's Notification Settings (User.on_update)
	ensure_no_email(login, email, changes)
	return email


def ensure_no_email(login, user, changes):
	"""No outgoing mail is set up, so the email that every bell also sends only logs an error (v15
	NotificationLog.after_insert); the master switch turns it off for every notification type."""
	if frappe.db.get_value("Notification Settings", user, "enable_email_notifications"):
		settings = frappe.get_doc("Notification Settings", user)
		settings.enable_email_notifications = 0
		settings.save(ignore_permissions=True)
		changes.append(f"User {login}: email notifications off")


def ensure_employee(user, first_name, last_name, reports_to, changes, joined="2026-12-01") -> str:
	"""The user's Employee record, active, reporting to `reports_to`, without User Permissions (PLAN 2.4)."""
	name = frappe.db.get_value("Employee", {"user_id": user})
	if name:
		employee = frappe.get_doc("Employee", name)
	else:
		employee = frappe.new_doc("Employee")
		employee.update(
			{
				"first_name": first_name,
				"last_name": last_name,
				"gender": "Prefer not to say",
				"date_of_birth": "1990-01-01",
				"date_of_joining": joined,
				"company": get_default_company(),
				"user_id": user,
			}
		)
	# With create_user_permission on, ERPNext limits the user to links to their own Employee in every DocType.
	wanted = {"status": "Active", "reports_to": reports_to, "create_user_permission": 0}
	differs = [field for field, value in wanted.items() if (employee.get(field) or None) != (value or None)]
	employee.update(wanted)
	if employee.is_new():
		employee.insert()
		changes.append(f"Employee {employee.name} ({user}): created")
	elif differs:
		employee.save()
		changes.append(f"Employee {employee.name} ({user}): {', '.join(differs)} fixed")
	# Saving with the flag off removes them only when the flag changes; clear any left from before.
	for permission in frappe.get_all(
		"User Permission", filters={"user": user, "allow": ("in", ("Employee", "Company"))}, pluck="name"
	):
		frappe.delete_doc("User Permission", permission)
		changes.append(f"User Permission {permission} of {user}: deleted")
	return employee.name


def ensure_history(changes):
	manager = ensure_user(HISTORY_MANAGER, "History", "Manager", ("Access Approver",), changes)
	manager_employee = ensure_employee(manager, "History", "Manager", None, changes, HISTORY_JOINED)
	requesters = []
	for number in range(1, HISTORY_EMPLOYEES + 1):
		last_name = f"Employee {number}"
		requester = ensure_user(
			f"history-employee-{number}",
			"History",
			last_name,
			EMPLOYEE_ROLES,
			changes,
			loaded(REQUESTER_WORKSPACE),
		)
		employee = ensure_employee(requester, "History", last_name, manager_employee, changes, HISTORY_JOINED)
		requesters.append((requester, employee))

	existing = frappe.get_all(
		AR, filters={"owner": ("in", [user for user, _ in requesters])}, fields=["owner", "workflow_state"]
	)
	enabled = set(frappe.get_all("Access Service", filters={"disabled": 0}, pluck="name"))
	today = getdate()
	if not existing:
		made = []
		for entry in PAST:
			rows = [row for row in entry.services if row[0] in enabled]
			if not rows:
				continue  # an admin disabled every service of this entry
			submitted = datetime.combine(add_days(today, -entry.days_ago), time.fromisoformat(entry.at))
			name = make_request(
				*requesters[entry.employee - 1], entry.request_type, rows, submitted, add_days(submitted, 7)
			)
			finish(name, entry, manager, submitted)
			made.append(name)
		changes.append(f"History: {len(made)} past requests created, {made[0]} to {made[-1]}")
	waiting = {row.owner for row in existing if row.workflow_state == PENDING}
	for entry in PENDING_NOW:
		requester = requesters[entry.employee - 1]
		rows = [row for row in entry.services if row[0] in enabled]
		if requester[0] in waiting or not rows:
			continue
		submitted = now_datetime() - timedelta(hours=entry.hours_ago)
		name = make_request(*requester, entry.request_type, rows, submitted, add_days(today, entry.needed_in))
		finish(name, None, manager, submitted)
		changes.append(f"History: pending {name} of history-employee-{entry.employee} created")


def make_request(requester, employee, request_type, rows, submitted, needed_by) -> str:
	"""File and submit a request as `requester` the way the desk does, then move it to `submitted`."""
	needed_by = getdate(needed_by)
	since = now_datetime()
	with acting_as(requester):
		doc = frappe.get_doc(
			{
				"doctype": AR,
				"employee": employee,
				"request_type": request_type,
				"justification": JUSTIFICATION[request_type],
				# Submit refuses a past date; the planned one is written back below.
				"needed_by": max(needed_by, getdate()),
				"services": [{"service": service, "access_level": level} for service, level in rows],
			}
		).insert()
	stamp(doc.name, since, submitted - timedelta(minutes=10))
	since = now_datetime()
	with acting_as(requester):
		apply_workflow(doc, "Submit")
	shown = frappe.db.get_value(AR, doc.name, "expires_at")
	timeout = timedelta(seconds=flt(frappe.get_cached_doc("Welcome Aboard Settings").approval_timeout))
	expires = expiry.expires_at(needed_by, submitted, timeout)
	frappe.db.set_value(
		AR,
		doc.name,
		{
			"needed_by": needed_by,
			"submitted_at": submitted,
			"first_submitted_at": submitted,
			"expires_at": expires,
		},
		update_modified=False,
	)
	# The round comment names the deadline (`start_round`).
	frappe.db.sql(
		"update `tabComment` set content = replace(content, %s, %s) where reference_doctype = %s and reference_name = %s",
		(format_datetime(shown), format_datetime(expires), AR, doc.name),
	)
	stamp(doc.name, since, submitted)
	return doc.name


def finish(name, entry: Past | None, manager, submitted):
	"""Take the entry's transition as the person who would, at the entry's time. A past request gets no outbox row;
	a pending one is synced like any other, so it waits for history-manager's Telegram link, which never comes."""
	if entry:
		if entry.action == "Expire":
			# The expiry job's path; it runs every minute.
			at = frappe.db.get_value(AR, name, "expires_at") + timedelta(minutes=1)
			act(name, "Expire", "Administrator", "System", at)
		elif entry.action == "Cancel":
			at = submitted + timedelta(hours=entry.hours)
			act(name, "Cancel", frappe.db.get_value(AR, name, "owner"), "ERPNext", at)
		else:
			at = submitted + timedelta(hours=entry.hours)
			act(name, entry.action, manager, entry.channel, at)
			frappe.db.set_value(
				AR, name, {"decided_at": at, "decision_hours": round(entry.hours, 2)}, update_modified=False
			)
			if entry.reason:
				since = now_datetime()
				with acting_as(manager):
					doc = frappe.get_doc(AR, name)
					doc.decision_comment = entry.reason
					doc.save()
				stamp(name, since, at + timedelta(minutes=5))
	show_final_values(name)
	if entry:
		outbox.skip_sync(name)


def act(name, action, user, channel, at):
	since = now_datetime()
	result = transitions.transition(name, action, user, channel)
	if result["status"] != "ok":
		frappe.throw(f"History {name}: {action} refused: {result['message']}")
	stamp(name, since, at)


def stamp(name, since, at):
	"""Move what was written for request `name` since `since` (real time) to the past moment `at`."""
	tables = [
		(AR, "name = %(name)s"),
		("Access Request Item", "parenttype = %(doctype)s and parent = %(name)s"),
		*((doctype, f"`{kind}` = %(doctype)s and `{ref}` = %(name)s") for doctype, kind, ref in TRAIL),
	]
	values = {"name": name, "doctype": AR, "since": since, "at": at}
	for doctype, where in tables:
		for field in ("creation", "modified"):
			frappe.db.sql(
				f"update `tab{doctype}` set `{field}` = %(at)s where {where} and `{field}` >= %(since)s",
				values,
			)
	# The assignment's own date (assign_to.add).
	frappe.db.sql(
		"update `tabToDo` set date = %(at)s where reference_type = %(doctype)s and reference_name = %(name)s"
		" and creation = %(at)s",
		values,
	)


def show_final_values(name):
	"""The Version trail recorded the real seed time; show the backdated values instead."""
	doc = frappe.get_doc(AR, name)
	for version in frappe.get_all(
		"Version", filters={"ref_doctype": AR, "docname": name}, fields=["name", "data"]
	):
		data = json.loads(version.data)
		changed = [change for change in data.get("changed", []) if change[0] in BACKDATED and change[2]]
		for change in changed:
			change[2] = doc.get_formatted(change[0])
		if changed:
			frappe.db.set_value("Version", version.name, "data", frappe.as_json(data), update_modified=False)


@contextmanager
def acting_as(user):
	previous = frappe.session.user
	frappe.set_user(user)
	try:
		yield
	finally:
		frappe.set_user(previous)
