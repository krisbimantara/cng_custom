// Default Required By (Purchase Order) dan Delivery Date (Sales Order) = tanggal transaksi + 7 hari.
// Hanya untuk dokumen draft yang header dan semua baris itemnya belum bertanggal, jadi tanggal dari Material
// Request / Quotation atau yang diketik pengguna tetap. Saat Date (transaction_date) diubah, ERPNext mengosongkan
// tanggal ini; di sini diisi lagi dari tanggal yang baru. Header yang terisi disalin ERPNext ke semua baris.
// Cadangan server-side: overrides/tanggal_default.py.

const CNG_HARI_DEFAULT = 7;

// abaikan_baris: saat Date diubah, header diisi walaupun baris masih bertanggal lama (Purchase Order ERPNext hanya
// mengosongkan header, bukan baris); header yang diisi lalu disalin ERPNext ke semua baris.
function cng_isi_tanggal_default(frm, field, abaikan_baris = false) {
	const doc = frm.doc;
	if (doc.docstatus !== 0 || !doc.transaction_date) return;
	if (doc.doctype === "Sales Order" && doc.skip_delivery_note) return;
	if (doc[field]) return;
	if (!abaikan_baris && (doc.items || []).some((d) => d[field])) return;
	frm.set_value(field, frappe.datetime.add_days(doc.transaction_date, CNG_HARI_DEFAULT));
}

function cng_tanggal_default_handlers(field) {
	return {
		onload(frm) {
			if (frm.is_new()) cng_isi_tanggal_default(frm, field);
		},
		// Handler ERPNext (terdaftar lebih dulu) mengosongkan tanggal; tunggu sampai selesai.
		transaction_date(frm) {
			setTimeout(() => cng_isi_tanggal_default(frm, field, true), 0);
		},
	};
}

frappe.ui.form.on("Purchase Order", cng_tanggal_default_handlers("schedule_date"));
frappe.ui.form.on("Sales Order", cng_tanggal_default_handlers("delivery_date"));
