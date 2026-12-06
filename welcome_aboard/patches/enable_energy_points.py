import frappe


def execute():
	"""Turn on Energy Points, so deciders earn the points of the "On Access Request Decision" rule (a fixture)."""
	settings = frappe.get_single("Energy Point Settings")
	if not settings.enabled:
		settings.enabled = 1
		settings.save()  # on_update drops the cached boot info, so the desk shows points at once
