// Advance Karyawan: daftar kasbon karyawan, satu baris per kasbon.

(() => {
	frappe.query_reports["Advance Karyawan"] = {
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
				fieldname: "report_date",
				label: __("Per Tanggal"),
				fieldtype: "Date",
				default: frappe.datetime.get_today(),
				reqd: 1,
			},
			{
				fieldname: "employee",
				label: __("Karyawan"),
				fieldtype: "Link",
				options: "Employee",
			},
			{
				fieldname: "department",
				label: __("Departemen"),
				fieldtype: "Link",
				options: "Department",
			},
			{
				fieldname: "account",
				label: __("Akun"),
				fieldtype: "Link",
				options: "Account",
				get_query: () => ({
					filters: {
						company: frappe.query_report.get_filter_value("company"),
						is_group: 0,
						root_type: "Asset",
					},
				}),
			},
			{
				fieldname: "bersisa",
				label: __("Hanya yang bersisa"),
				fieldtype: "Check",
				default: 0,
			},
		],
	};
})();
