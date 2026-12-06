# welcome_aboard

Frappe app of **Welcome Aboard**: access requests in ERPNext, approved through Telegram (ERPNext → Activepieces →
Telegram → back to ERPNext). This repository holds only the app: DocTypes, Workflow and other fixtures, the decision and
linking API, the outbox, scheduler jobs. A custom ERPNext image is built from `apps.json` in the project repository,
which clones this repository from GitHub by branch.

## Project rules

The working rules, the plan and the requirements live in the project repository (github.com/AlionaVr/WelcomeAboard,
local checkout `~/test-task`). Its rules are imported below and apply here too; paths in them are relative to
`~/test-task`.

@~/test-task/CLAUDE.md

This repository is public: never copy text from `~/test-task/docs/TASK.md` into it.

## App facts

- Configuration before code (fork F1 = C): DocTypes, Workflow, Roles, Notifications, Number Cards and the Workspace are
  built in the ERPNext UI with `developer_mode` on, then exported as files and fixtures into this app. Code only for the
  decision API, the outbox, Telegram linking and expiry.
- For now ERPNext runs locally in WSL: Docker Compose from the project repository's `deploy/`, with a custom
  `frappe_docker` image built from `apps.json`, which clones this repository from GitHub (PLAN Decision log: Local,
  F8b). A public host comes later.
- `welcome_aboard/core` never imports frappe: rules that need no database live there and are unit-tested locally;
  controllers and the API call them.
- Frappe specifics:
    - every `@frappe.whitelist()` method checks its caller; no `allow_guest`;
    - `ignore_permissions=True` only with a comment saying why;
    - calls to Activepieces run after commit (`enqueue_after_commit`), never inside the request transaction.
- A site setting the process needs (Energy Points on) comes from a one-time patch that `after_install` also runs:
  `install-app` marks every patch as done without running it. Never ship a Single as a fixture: migrate re-imports
  it whole every time. Fixture sync re-imports each record with `force` (delete, then insert), so the first sync
  re-creates a record made in the desk (v15 source).
- Secrets live on the site only (Password fields of Welcome Aboard Settings, `site_config.json`). Never export Welcome
  Aboard Settings, User records or API keys as fixtures: a fixture is a committed file.
- `apps.json` clones `main`: never rewrite its pushed history.

## Commands

Locally, from this repository (no Frappe needed):

- Tests of `welcome_aboard/core`: `python3 -m unittest discover -s welcome_aboard/core -t .`; also on the oldest
  supported Python: `uv run --no-project --python 3.11 python -m unittest discover -s welcome_aboard/core -t .`.
- Lint and format with the version `.pre-commit-config.yaml` pins: `uvx ruff@0.8.1 format . && uvx ruff@0.8.1 check .`.

On the local stack: assumption until T04 confirms them. Run from the compose directory in the project repository:

- Schema or fixture change: `docker compose exec backend bench --site <site> migrate`.
- Export fixtures: `docker compose exec backend bench --site <site> export-fixtures --app welcome_aboard`.
- Tests: `docker compose exec backend bench --site <site> run-tests --app welcome_aboard`.
- Python change: restart the affected containers (`backend`, `queue-*`, `scheduler`).
- Console: `docker compose exec backend bench --site <site> console`.
