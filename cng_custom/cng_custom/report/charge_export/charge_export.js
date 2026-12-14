// Charge Export: rekap pengiriman ekspor satu bulan, per Sales Invoice dan kontainernya.

(() => {
	const BULAN = [
		"Januari", "Februari", "Maret", "April", "Mei", "Juni",
		"Juli", "Agustus", "September", "Oktober", "November", "Desember",
	];
	// Default: bulan lalu (rekap dibuat awal bulan berikutnya).
	const lalu = frappe.datetime.str_to_obj(frappe.datetime.add_months(frappe.datetime.get_today(), -1));

	frappe.query_reports["Charge Export"] = {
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
				fieldname: "bulan",
				label: __("Bulan"),
				fieldtype: "Select",
				options: BULAN,
				default: BULAN[lalu.getMonth()],
				reqd: 1,
			},
			{
				fieldname: "tahun",
				label: __("Tahun"),
				fieldtype: "Int",
				default: lalu.getFullYear(),
				reqd: 1,
			},
			{
				fieldname: "customer",
				label: __("Customer"),
				fieldtype: "Link",
				options: "Customer",
			},
		],

		formatter(value, row, column, data, default_formatter) {
			if (data && column.fieldtype === "Currency") {
				// Sel uang kosong (baris kontainer ke-2 dst.) jangan tampil "SGD 0".
				if (data[column.fieldname] == null) return "";
				// Tampil kode mata uang seperti Excel: "SGD 80", "IDR 7.000.000" (bukan "$ 80,00" / "Rp 0,00").
				const kode = data[column.options] || "";
				const angka = format_number(data[column.fieldname], null, 0);
				value = `<div style="text-align: right">${kode} ${angka}</div>`;
				return data.is_total ? `<b>${value}</b>` : value;
			}
			value = default_formatter(value, row, column, data);
			if (data && data.is_total) return `<b>${value}</b>`;
			return value;
		},
	};
})();
