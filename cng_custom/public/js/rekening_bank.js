// Company Bank Account (cng_rekening_bank) di Sales Order dan Sales Invoice: rekening perusahaan yang dicetak di
// Bank Detail. Default dari Company Bank Account di master Customer (bila mata uangnya sama dengan dokumen), selain
// itu rekening perusahaan yang mata uangnya sama dengan dokumen (lihat overrides/rekening_bank.py). Bisa diganti;
// pilihan pengguna tidak ditimpa kecuali Customer, Company atau mata uang dokumen berubah dan rekening itu tidak
// lagi cocok.
// Event currency juga dipicu ERPNext saat tanggal berubah, jadi pembanding mata uang terakhir disimpan di frm.

const CNG_REKENING = "cng_rekening_bank";

function cng_isi_rekening(frm, pertahankan) {
	const doc = frm.doc;
	if (doc.docstatus !== 0 || !doc.company) return;
	frappe.call({
		method: "cng_custom.overrides.rekening_bank.rekening_default",
		args: {
			company: doc.company,
			customer: doc.customer || null,
			currency: doc.currency || null,
			rekening_sekarang: pertahankan ? doc[CNG_REKENING] || null : null,
		},
		callback(r) {
			if ((r.message || "") !== (frm.doc[CNG_REKENING] || "")) {
				frm.set_value(CNG_REKENING, r.message || "");
			}
		},
	});
}

const cng_rekening_handlers = {
	setup(frm) {
		frm.set_query(CNG_REKENING, (doc) => ({
			filters: { is_company_account: 1, company: doc.company, disabled: 0 },
		}));
	},
	onload(frm) {
		frm._cng_mata_uang = frm.doc.currency;
		if (frm.is_new() && !frm.doc[CNG_REKENING] && frm.doc.customer) cng_isi_rekening(frm, false);
	},
	refresh(frm) {
		frm._cng_mata_uang = frm.doc.currency;
	},
	customer(frm) {
		if (frm.doc.customer) cng_isi_rekening(frm, false);
	},
	company(frm) {
		cng_isi_rekening(frm, true);
	},
	currency(frm) {
		const berubah = frm.doc.currency !== frm._cng_mata_uang;
		frm._cng_mata_uang = frm.doc.currency;
		if (!frm.doc[CNG_REKENING] || berubah) cng_isi_rekening(frm, true);
	},
};

frappe.ui.form.on("Sales Order", cng_rekening_handlers);
frappe.ui.form.on("Sales Invoice", cng_rekening_handlers);
