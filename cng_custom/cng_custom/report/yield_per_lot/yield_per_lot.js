// Copyright (c) 2026, CNG and contributors
// For license information, please see license.txt

frappe.query_reports["Yield per Lot"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Perusahaan"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "lot",
			label: __("Lot"),
			fieldtype: "Link",
			options: "Batch",
		},
		{
			fieldname: "from_date",
			label: __("Dari Tanggal"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
		},
		{
			fieldname: "to_date",
			label: __("Sampai Tanggal"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
	],

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && data.is_total) {
			value = `<b>${value}</b>`;
		} else if (data && data.is_summary && column.fieldname === "tahap") {
			value = `<i>${value}</i>`;
		}
		return value;
	},
};
