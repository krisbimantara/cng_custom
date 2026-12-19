frappe.listview_settings["Purchase Deposit"] = {
	add_fields: ["status", "outstanding_amount", "currency"],
	has_indicator_for_draft: 1,
	get_indicator(doc) {
		const warna = {
			Draft: "gray",
			Unpaid: "orange",
			Paid: "blue",
			"Partly Settled": "purple",
			Settled: "green",
			Cancelled: "red",
		};
		return [__(doc.status), warna[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
