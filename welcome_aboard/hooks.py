app_name = "welcome_aboard"
app_title = "Welcome Aboard"
app_publisher = "AlionaVr"
app_description = "Access request approval in Telegram for ERPNext"
app_email = "alonavershilo@yandex.by"
app_license = "mit"

# Apps
# ------------------

required_apps = ["erpnext"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "welcome_aboard",
# 		"logo": "/assets/welcome_aboard/logo.png",
# 		"title": "Welcome Aboard",
# 		"route": "/welcome_aboard",
# 		"has_permission": "welcome_aboard.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/welcome_aboard/css/welcome_aboard.css"
# app_include_js = "/assets/welcome_aboard/js/welcome_aboard.js"

# include js, css files in header of web template
# web_include_css = "/assets/welcome_aboard/css/welcome_aboard.css"
# web_include_js = "/assets/welcome_aboard/js/welcome_aboard.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "welcome_aboard/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "welcome_aboard/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "welcome_aboard.utils.jinja_methods",
# 	"filters": "welcome_aboard.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "welcome_aboard.install.before_install"
# install-app marks every patch as done without running it, so a new site runs this one here.
after_install = "welcome_aboard.patches.enable_energy_points.execute"

# Uninstallation
# ------------

# before_uninstall = "welcome_aboard.uninstall.before_uninstall"
# after_uninstall = "welcome_aboard.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "welcome_aboard.utils.before_app_install"
# after_app_install = "welcome_aboard.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "welcome_aboard.utils.before_app_uninstall"
# after_app_uninstall = "welcome_aboard.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "welcome_aboard.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "welcome_aboard.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "welcome_aboard.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["welcome_aboard.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

permission_query_conditions = {
	"Access Request": "welcome_aboard.approval.permissions.query_conditions",
	"Telegram Link": "welcome_aboard.approval.permissions.link_query_conditions",
	"Access Request Notification": "welcome_aboard.approval.permissions.outbox_query_conditions",
	"Energy Point Log": "welcome_aboard.approval.permissions.energy_log_query_conditions",
}

has_permission = {
	"Access Request": "welcome_aboard.approval.permissions.has_permission",
	"Telegram Link": "welcome_aboard.approval.permissions.link_has_permission",
	"Access Request Notification": "welcome_aboard.approval.permissions.outbox_has_permission",
	"Energy Point Log": "welcome_aboard.approval.permissions.energy_log_has_permission",
}

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

scheduler_events = {
	# Outbox retries and claims that ran out (PLAN 2.10); new rows are delivered by after-commit jobs.
	# Expiry and reminders (Q8, E14).
	"cron": {
		"* * * * *": [
			"welcome_aboard.telegram.outbox.deliver_due",
			"welcome_aboard.approval.deadlines.run",
		]
	},
}

# scheduler_events = {
# 	"all": [
# 		"welcome_aboard.tasks.all"
# 	],
# 	"daily": [
# 		"welcome_aboard.tasks.daily"
# 	],
# 	"hourly": [
# 		"welcome_aboard.tasks.hourly"
# 	],
# 	"weekly": [
# 		"welcome_aboard.tasks.weekly"
# 	],
# 	"monthly": [
# 		"welcome_aboard.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "welcome_aboard.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "welcome_aboard.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "welcome_aboard.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["welcome_aboard.utils.before_request"]
# after_request = ["welcome_aboard.utils.after_request"]

# Job Events
# ----------
# before_job = ["welcome_aboard.utils.before_job"]
# after_job = ["welcome_aboard.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"welcome_aboard.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

# Fixtures
# --------
# Records exported by `bench export-fixtures` and loaded on install and migrate.

fixtures = [
	{
		"dt": "Role",
		"filters": [
			[
				"name",
				"in",
				[
					"Access Requester",
					"Access Approver",
					"Access Manager",
					"Access Admin",
					"WA Integration",
					"WA System",
				],
			]
		],
	},
	{
		"dt": "Workflow State",
		"filters": [
			["name", "in", ["Draft", "Pending Approval", "Approved", "Rejected", "Expired", "Cancelled"]]
		],
	},
	{
		"dt": "Workflow Action Master",
		"filters": [["name", "in", ["Submit", "Approve", "Reject", "Cancel", "Expire", "Resubmit"]]],
	},
	{"dt": "Workflow", "filters": [["name", "=", "Access Request Approval"]]},
	# Bell notifications (PLAN 2.9), by name, like the dashboard below.
	{
		"dt": "Notification",
		"filters": [["name", "in", ["Access Request Decided", "Telegram Delivery Problem"]]],
	},
	# Points for deciding a request. Energy Point Settings is no fixture: a Single is re-imported whole on every
	# migrate, which would reset its allocation dates; patches/enable_energy_points.py turns it on once.
	{"dt": "Energy Point Rule", "filters": [["name", "in", ["On Access Request Decision"]]]},
	# Manager dashboard (T29), by name: a card an admin adds later in the UI stays out of git.
	{
		"dt": "Number Card",
		"filters": [
			[
				"name",
				"in",
				[
					"Pending Now",
					"Overdue Pending",
					"Approved (Last 30 Days)",
					"Rejected (Last 30 Days)",
					"Expired (Last 30 Days)",
					"Avg Hours to Decision (Last 30 Days)",
					"Waiting for Telegram Link",
					"Delivery Failed (Last 7 Days)",
					"Delivery Stuck",
				],
			]
		],
	},
	{
		"dt": "Dashboard Chart",
		"filters": [
			["name", "in", ["Requests per Week", "Request Status Split", "Avg Hours to Decision per Week"]]
		],
	},
	{"dt": "Report", "filters": [["name", "in", ["Pending Requests (Oldest First)"]]]},
	# Last, because the managers' one links the cards, charts and report; the requesters' one is their landing
	# page (demo.py). Modules stay empty, or a desk save in developer mode would also write them under
	# welcome_aboard/workspace/.
	{"dt": "Workspace", "filters": [["name", "in", ["Welcome Aboard", "My Access Requests"]]]},
]
