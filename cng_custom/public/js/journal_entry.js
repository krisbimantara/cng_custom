// Accounts: dropdown Entry Type hanya menampilkan tipe yang dipakai manual (scope Accounts CNG).
// Opsi field tidak diubah di meta (bukan Property Setter), jadi Journal Entry yang dibuat sistem
// (Exchange Gain Or Loss, Exchange Rate Revaluation, Depreciation Entry, dll.) tetap valid.
// Hanya berlaku di form; Administrator tetap melihat semua tipe.

const CNG_VISIBLE_ENTRY_TYPES = [
	"Journal Entry",
	"Bank Entry",
	"Cash Entry",
	"Debit Note",
	"Credit Note",
	"Opening Entry",
	"Write Off Entry",
];

function cng_filter_entry_types(frm) {
	if (frappe.session.user === "Administrator") return;

	// Opsi asli dari meta doctype (bukan salinan per dokumen yang diubah di bawah), agar urutannya tetap.
	const all = (frappe.meta.get_docfield("Journal Entry", "voucher_type").options || "").split("\n");
	const current = frm.doc.voucher_type;
	const options = all.filter((type) => CNG_VISIBLE_ENTRY_TYPES.includes(type) || type === current);

	frm.set_df_property("voucher_type", "options", options.join("\n"));
}

frappe.ui.form.on("Journal Entry", {
	onload: cng_filter_entry_types,
	refresh: cng_filter_entry_types,
});
