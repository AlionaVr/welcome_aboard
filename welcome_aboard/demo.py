"""Idempotent demo data for reviewers (PLAN 7.7): the service catalogue and demo sets of a manager and an employee.

Run: bench --site <site> execute welcome_aboard.demo.seed [--kwargs "{'sets': ['a', 'b']}"]
A rerun adds what is missing and repairs what the demo needs; it never sets passwords (they go only into the
submission message: bench --site <site> set-password <login>) and never deletes anything but the Employee User
Permissions that would hide other people's requests.
"""

import frappe
from erpnext import get_default_company

SERVICES = ("Jira", "GitLab", "Email", "1C", "Test environment")
DOMAIN = "welcome-aboard.example"  # .example never receives mail
MANAGER_ROLES = ("Access Manager", "Access Approver")
EMPLOYEE_ROLES = ("Access Requester",)
# The tracker's read-only role (project repository, tracker/load_tracker.py); added when the tracker is loaded.
TRACKER_READER = "Tracker Reader"


def seed(sets=("a", "b")) -> list[str]:
	changes = []
	ensure_services(changes)
	# Logins in PLAN 7.7 are names like manager-a, not emails.
	if not frappe.db.get_single_value("System Settings", "allow_login_using_user_name"):
		frappe.db.set_single_value("System Settings", "allow_login_using_user_name", 1)
		changes.append("System Settings: login with user name allowed")
	for demo_set in sets:
		ensure_set(demo_set, changes)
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
	manager = ensure_user(f"manager-{demo_set}", "Manager", suffix, manager_roles, changes)
	employee = ensure_user(f"employee-{demo_set}", "Employee", suffix, EMPLOYEE_ROLES, changes)
	manager_employee = ensure_employee(manager, "Manager", suffix, None, changes)
	ensure_employee(employee, "Employee", suffix, manager_employee, changes)


def ensure_user(login, first_name, last_name, roles, changes) -> str:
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
	if user.is_new() or changed:
		user.save()
	return email


def ensure_employee(user, first_name, last_name, reports_to, changes) -> str:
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
				"date_of_joining": "2026-12-01",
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
