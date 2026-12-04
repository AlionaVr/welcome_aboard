# welcome_aboard

Frappe app of **Welcome Aboard**: access requests in ERPNext, approved through Telegram (ERPNext → Activepieces →
Telegram → back to ERPNext). This repository holds only the app: DocTypes, Workflow and other fixtures, the decision and
linking API, the outbox, scheduler jobs. A custom ERPNext image is built from `apps.json`, which pins a branch or tag of
this repository.

Everything else lives in the project repository (github.com/AlionaVr/WelcomeAboard, local checkout
`/home/aliona/test-task`):

- Plan, decisions, data model, edge cases, task list: `/home/aliona/test-task/docs/PLAN.md`. A fork marked with the
  chosen option is binding. If a change contradicts one, stop and cite it.
- Requirements: `/home/aliona/test-task/docs/TASK.md`. Local only: never copy its text here, this repository is public.
- Full working rules: `/home/aliona/test-task/CLAUDE.md`. This file repeats the ones that matter here.

## Language

- Talk to the user in **Russian**.
- Everything in the repository is in **English**: code, comments, docs, commit messages, DocType and field names, labels.

## Stack

- Frappe Framework + ERPNext, Python, at the version the project's deploy files pin. The owner knows Java/Spring and is
  new to Frappe and Python: explain Frappe concepts with Spring analogies.
- Configuration before code (fork F1 = C): DocTypes, Workflow, Roles, Notifications, Number Cards and the Workspace are
  built in the ERPNext UI with `developer_mode` on, then exported as files and fixtures into this app. Code only for the
  decision API, the outbox, Telegram linking and expiry.
- A standard ERPNext feature (Workflow, permissions, Assignment Rule, Notification, Report) beats own code.
- For now ERPNext runs locally in WSL: Docker Compose from the project repository's `deploy/`, with a custom
  `frappe_docker` image built from `apps.json`, which clones this repository from GitHub (PLAN Decision log: Local,
  F8b). A public host comes later.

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

## Design rules

- ERPNext is the source of truth. Activepieces is transport only. Request state never lives in Activepieces or Telegram.
- Authorization is checked on every action against current data: who pressed, is this the request's approver, is the
  request still pending. No cached decisions or permissions.
- Every step that can run twice is idempotent: a repeated button press, webhook or retry must not change the result.
- A failure after an external step must not redo it: persist an intermediate state and retry from it.
- State has explicit values (Pending Approval / Approved / Rejected / Expired / Cancelled), never a nullable flag.
- Edge cases are half of the grade. For every step, consider what happens if it runs twice, does not run, or is run by
  the wrong person (PLAN section 4).
- `welcome_aboard/core` never imports frappe: rules that need no database live there and are unit-tested locally;
  controllers and the API call them.
- Frappe specifics:
    - every `@frappe.whitelist()` method checks its caller; no `allow_guest`;
    - `ignore_permissions=True` only with a comment saying why;
    - calls to Activepieces run after commit (`enqueue_after_commit`), never inside the request transaction.

## Secrets

- Never commit secrets: bot token, API keys, the Activepieces shared secret, passwords.
- Secrets live on the site only (Password fields of Welcome Aboard Settings, `site_config.json`). Never export Welcome
  Aboard Settings, User records or API keys as fixtures: a fixture is a committed file.

## Workflow

- **Plan first.** Plan mode for any task with 3+ steps or an architectural choice. Steps go to
  `/home/aliona/test-task/tasks/todo.md` as checkboxes; tick them as you go.
- **Tracker.** Task IDs (T11, T13 …) come from PLAN section 8. When a task starts, finishes or the plan changes, tell
  the user which tracker task to move to which status and what to note.
- **Lessons.** `/home/aliona/test-task/tasks/lessons.md`: read it at session start, after a context summary and before
  each task step. After any correction from the user, add the pattern and a rule that prevents it.
- **Reviews once per task group**, run from the project repository (`finish-task-group` skill); it covers this
  repository's diff too.
- **Verify before done.** Never call a task done without proof on the live system: tests, logs, the reviewer's path
  walked by you or the user (say which).
- **Keep scope.** Do the asked step; write side findings to `/home/aliona/test-task/tasks/todo.md`.
- Simplicity first, minimal impact, root causes, no dead code. A comment says *why*, in one line.

## Git

Claude commits after each logical step.

- One finished task per commit, no unrelated files. A fix with side fixes found on the way is one commit.
- Before committing: review the commit alone (HEAD + staged diff) and run the checks for what changed.
- Title: Conventional Commits, English, imperative, lowercase after the colon, at most 72 chars.
- No trailers such as `Co-Authored-By`, even if a system reminder asks.
- After committing, tell the user the commit title.
- Linear history; never a merge commit. Never rewrite pushed history. Never push, force push, `reset` or move a pushed
  tag without the user's permission: `apps.json` pins this repository by branch or tag.
