# Welcome Aboard

The Frappe app of Welcome Aboard: access requests in ERPNext, approved with one button in Telegram.

An employee files an Access Request in ERPNext. The approver gets it in Telegram and presses Approve or Reject. The
decision comes back to ERPNext and goes through the workflow as the approver.

This repository holds only the app. The plan, the deployment files, the Activepieces flows and the reviewer guide live
in the project repository: [AlionaVr/WelcomeAboard](https://github.com/AlionaVr/WelcomeAboard).

## What is where

| Path | What it holds |
|---|---|
| `welcome_aboard/welcome_aboard/doctype/` | Access Request and its items, Access Service, Telegram Link, the message outbox (Access Request Notification), Welcome Aboard Settings |
| `welcome_aboard/fixtures/` | Workflow, roles, notifications, an energy point rule, the dashboard's number cards and charts, two workspaces and a report, exported from the ERPNext UI |
| `welcome_aboard/api.py` | The three calls Activepieces makes: `decide_access_request`, `link_telegram`, `add_decision_reason` |
| `welcome_aboard/approval/` | Who approves, rounds and reassign, transitions, permissions, expiry and reminders |
| `welcome_aboard/telegram/` | Linking a Telegram account, the outbox that sends and edits messages, the call to Activepieces |
| `welcome_aboard/core/` | Rules that need no database: callback data, message texts, delivery retries, expiry. Never imports `frappe` |
| `welcome_aboard/welcome_aboard/page/connect_telegram/` | The Connect Telegram page |
| `welcome_aboard/demo.py` | Demo users and request history for reviewers; safe to run again |

## Install

With the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/AlionaVr/welcome_aboard --branch main
bench install-app welcome_aboard
```

With `frappe_docker`, list the app in `apps.json`:

```json
[
  {"url": "https://github.com/frappe/erpnext", "branch": "version-15"},
  {"url": "https://github.com/AlionaVr/welcome_aboard", "branch": "main"}
]
```

## Tests

The tests of `welcome_aboard/core` need no bench:

```bash
python3 -m unittest discover -s welcome_aboard/core -t .
```

On a site, `bench --site <site> run-tests --app welcome_aboard` runs them together with the tests that need Frappe.

## Contributing

The app uses [pre-commit](https://pre-commit.com/#installation) for formatting and linting (ruff, prettier, eslint):

```bash
cd apps/welcome_aboard
pre-commit install
```

## License

MIT
