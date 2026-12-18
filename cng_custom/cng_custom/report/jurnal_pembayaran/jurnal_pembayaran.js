// Jurnal Pembayaran: baris GL Payment Entry, langsung disusul baris Journal Entry selisih kurs yang dibuat darinya.

frappe.query_reports["Jurnal Pembayaran"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("Dari Tanggal"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(),
		},
		{
			fieldname: "to_date",
			label: __("Sampai Tanggal"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
		{
			fieldname: "payment_entry",
			label: __("Payment Entry"),
			fieldtype: "Link",
			options: "Payment Entry",
			get_query: () => ({
				filters: { docstatus: 1, company: frappe.query_report.get_filter_value("company") },
			}),
		},
		{
			fieldname: "payment_type",
			label: __("Payment Type"),
			fieldtype: "Select",
			options: ["", "Receive", "Pay", "Internal Transfer"],
		},
		{
			fieldname: "party_type",
			label: __("Party Type"),
			fieldtype: "Select",
			options: ["", "Customer", "Supplier", "Employee", "Shareholder"],
			on_change: () => frappe.query_report.set_filter_value("party", ""),
		},
		{
			fieldname: "party",
			label: __("Party"),
			fieldtype: "Dynamic Link",
			options: "party_type",
		},
		{
			fieldname: "hanya_selisih_kurs",
			label: __("Hanya yang ada selisih kurs"),
			fieldtype: "Check",
		},
	],

	formatter(value, row, column, data, default_formatter) {
		if (!data) return default_formatter(value, row, column, data);
		// Sel kosong (mis. Valas di baris akun Rupiah, sisi Kredit di baris debit) jangan tampil "0,00".
		if (column.fieldtype === "Currency" && data[column.fieldname] == null) return "";
		if (data.bold && column.fieldname === "account") return `<b>${frappe.utils.escape_html(value)}</b>`;
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "laba_kurs" && data.laba_kurs < 0) {
			value = `<span style="color: var(--red-600)">${value}</span>`;
		}
		return data.bold ? `<b>${value}</b>` : value;
	},
};
