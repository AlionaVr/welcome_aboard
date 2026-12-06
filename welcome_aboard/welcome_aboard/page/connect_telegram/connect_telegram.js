// Connect Telegram (PLAN 2.7): a one-time link that ties the Telegram account pressing Start to this user.
frappe.pages["connect-telegram"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Connect Telegram"),
		single_column: true,
	});
	const $state = $('<p class="text-medium"></p>').appendTo(page.main);
	$('<p class="text-muted"></p>')
		.text(
			__(
				"Press Connect Telegram, then Start in the bot. The bot replies with the account it connected. Connecting another Telegram account replaces this one."
			)
		)
		.appendTo(page.main);
	const $link = $("<div></div>").appendTo(page.main);

	wrapper.show_state = () =>
		frappe.db
			.get_value("Telegram Link", frappe.session.user, ["name", "username"])
			.then((r) => {
				const row = r.message || {};
				if (!row.name) {
					$state.text(
						__(
							"Telegram is not connected: approval requests cannot reach you there yet."
						)
					);
				} else if (row.username) {
					$state.text(__("Connected to Telegram as @{0}.", [row.username]));
				} else {
					$state.text(__("Connected to Telegram."));
				}
			});

	page.set_primary_action(__("Connect Telegram"), () =>
		frappe
			.call({ method: "welcome_aboard.telegram.linking.get_connect_link", type: "POST" })
			.then((r) => {
				// A link, not window.open: the browser blocks a pop-up opened after the server call.
				$link.empty().append(
					$("<a>", {
						class: "btn btn-primary btn-sm",
						href: r.message.url,
						target: "_blank",
						rel: "noopener noreferrer",
						text: __("Open the bot in Telegram"),
					}),
					$('<p class="text-muted small mt-2"></p>').text(
						__("The link works once, for {0} minutes. Do not share it.", [
							r.message.minutes,
						])
					)
				);
			})
	);
	page.set_secondary_action(__("Refresh"), () => wrapper.show_state());
	wrapper.show_state();
};

frappe.pages["connect-telegram"].on_page_show = function (wrapper) {
	if (wrapper.show_state) wrapper.show_state();
};
