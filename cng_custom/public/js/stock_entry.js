// Stock: dropdown Stock Entry Type hanya menampilkan tipe yang dipakai CNG (sama seperti Entry Type di Journal Entry).
// Record Stock Entry Type lain tidak dihapus atau dinonaktifkan, jadi Stock Entry yang dibuat sistem atau dari
// dokumen lain (Work Order, Material Request, dll.) tetap valid. Hanya berlaku di form; Administrator tetap
// melihat semua tipe.

const CNG_VISIBLE_STOCK_ENTRY_TYPES = ["Material Receipt", "Material Issue", "Material Transfer", "Crushing"];

function cng_filter_stock_entry_types(frm) {
	if (frappe.session.user === "Administrator") return;

	// Menggantikan query bawaan ERPNext (dipasang di setup controller); tipe yang sudah terisi tetap bisa dipilih.
	frm.set_query("stock_entry_type", () => {
		const names = [...CNG_VISIBLE_STOCK_ENTRY_TYPES];
		if (frm.doc.stock_entry_type && !names.includes(frm.doc.stock_entry_type)) {
			names.push(frm.doc.stock_entry_type);
		}
		return { filters: { name: ["in", names] } };
	});
}

frappe.ui.form.on("Stock Entry", {
	onload: cng_filter_stock_entry_types,
	refresh: cng_filter_stock_entry_types,
});
