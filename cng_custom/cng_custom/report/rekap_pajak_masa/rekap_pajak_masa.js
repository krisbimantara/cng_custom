// Rekap Pajak Masa: PPN, PPh 23, atau PPh 21 satu bulan, per dokumen.

(() => {
	const BULAN = [
		"Januari", "Februari", "Maret", "April", "Mei", "Juni",
		"Juli", "Agustus", "September", "Oktober", "November", "Desember",
	];
	// Default: masa bulan lalu (yang dilaporkan di awal bulan ini).
	const lalu = frappe.datetime.str_to_obj(frappe.datetime.add_months(frappe.datetime.get_today(), -1));

	const MERAH = ["Belum ada No. Faktur", "Belum ada No. Bukti Potong"];

	frappe.query_reports["Rekap Pajak Masa"] = {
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
				fieldname: "jenis_pajak",
				label: __("Jenis Pajak"),
				fieldtype: "Select",
				options: ["PPN", "PPh 23", "PPh 21"],
				default: "PPN",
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
		],

		formatter(value, row, column, data, default_formatter) {
			// Sel uang yang memang kosong (mis. kolom Masukan di baris Keluaran) jangan tampil "Rp 0,00".
			if (data && column.fieldtype === "Currency" && data[column.fieldname] == null) return "";
			value = default_formatter(value, row, column, data);
			if (!data) return value;
			if (column.fieldname === "status" && MERAH.includes(data.status)) {
				return `<span style="color: var(--red-600); font-weight: 600">${value}</span>`;
			}
			if (column.fieldname === "status" && data.status === "Setoran / pelunasan") {
				return `<span class="text-muted">${value}</span>`;
			}
			return value;
		},
	};
})();
