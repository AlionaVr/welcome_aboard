### Welcome Aboard

Access request approval in Telegram for ERPNext.

This is the Frappe app of the Welcome Aboard process. The plan, deployment files and Activepieces flows live in the
project repository: [AlionaVr/WelcomeAboard](https://github.com/AlionaVr/WelcomeAboard).

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/AlionaVr/welcome_aboard --branch main
bench install-app welcome_aboard
```

With `frappe_docker`, list the app in `apps.json` with a branch or a tag:

```json
[
  {"url": "https://github.com/frappe/erpnext", "branch": "version-15"},
  {"url": "https://github.com/AlionaVr/welcome_aboard", "branch": "v0.0.1"}
]
```

### Development

`welcome_aboard/core` holds the rules that need no database (callback data, Telegram messages, delivery retries,
expiry). It never imports `frappe`, so its tests run without a bench:

```bash
python3 -m unittest discover -s welcome_aboard/core -t .
```

On a site, `bench --site <site> run-tests --app welcome_aboard` runs them together with the tests that need Frappe.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/welcome_aboard
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade

### License

MIT
