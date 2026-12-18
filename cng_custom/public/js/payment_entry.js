// Accounts: Cheque/Reference No dan Date tidak wajib (lihat overrides/payment_entry.py). Selain
// mandatory_depends_on (dikosongkan lewat Property Setter), payment_entry.js ERPNext memanggil
// frm.toggle_reqd(["reference_no", "reference_date"], ...) setiap kali akun Bank dipilih. Panggilan itu
// disaring di sini supaya kedua field tidak pernah ditandai wajib.

const CNG_OPTIONAL_FIELDS = ["reference_no", "reference_date"];

frappe.ui.form.on("Payment Entry", {
	setup(frm) {
		const toggle_reqd = frm.toggle_reqd.bind(frm);
		frm.toggle_reqd = (fnames, mandatory) => {
			if (!mandatory) return toggle_reqd(fnames, mandatory);
			const names = (Array.isArray(fnames) ? fnames : [fnames]).filter(
				(f) => !CNG_OPTIONAL_FIELDS.includes(f)
			);
			if (names.length) toggle_reqd(names, mandatory);
		};
	},
	refresh(frm) {
		cng_tombol_jurnal_pembayaran(frm);
	},
});

// Accounts: Journal Entry selisih kurs (Exchange Gain Or Loss) tidak ikut di General Ledger bila difilter satu
// Voucher No. Tombol "Ledger" bawaan ERPNext (show_general_ledger, dipasang di refresh sebelum handler ini) diganti
// satu dropdown "Ledger": General Ledger (sama dengan tombol bawaan) dan Jurnal + Selisih Kurs (report Jurnal
// Pembayaran: Payment Entry ini beserta Journal Entry selisih kursnya).
function cng_tombol_jurnal_pembayaran(frm) {
	if (frm.doc.docstatus === 0) return;
	const grup = __("Ledger");
	frm.remove_custom_button(grup);
	frm.add_custom_button(
		__("General Ledger"),
		() => {
			frappe.route_options = {
				voucher_no: frm.doc.name,
				from_date: frm.doc.posting_date,
				to_date: moment(frm.doc.modified).format("YYYY-MM-DD"),
				company: frm.doc.company,
				categorize_by: "",
				show_cancelled_entries: frm.doc.docstatus === 2,
			};
			frappe.set_route("query-report", "General Ledger");
		},
		grup
	);
	if (frm.doc.docstatus !== 1) return;
	frm.add_custom_button(
		__("Jurnal + Selisih Kurs"),
		() => {
			frappe.route_options = { company: frm.doc.company, payment_entry: frm.doc.name };
			frappe.set_route("query-report", "Jurnal Pembayaran");
		},
		grup
	);
}

// Accounts: Get Outstanding Invoices mengisi Paid Amount dengan total sisa semua invoice yang diambil. Bila baris
// invoice dihapus, Paid Amount (dan Received Amount yang masih hasil hitungan otomatis) ikut turun ke total sisa
// invoice yang tersisa. Hanya untuk penerimaan dari Customer, dan hanya bila Paid Amount masih sama dengan total
// sebelum baris dihapus: jumlah yang diketik user tidak diubah.
function cng_total_sisa(frm) {
	let positif = 0;
	let negatif = 0;
	for (const r of frm.doc.references || []) {
		const sisa = flt(r.outstanding_amount);
		if (sisa > 0) positif += sisa;
		else negatif += Math.abs(sisa);
	}
	return positif - negatif;
}

function cng_presisi(frm, field) {
	return frappe.meta.get_field_precision(frappe.meta.get_field("Payment Entry", field), frm.doc);
}

frappe.ui.form.on("Payment Entry Reference", {
	before_references_remove(frm) {
		const d = frm.doc;
		// Hapus beberapa baris sekaligus memicu event ini per baris: catat keadaan sebelum baris pertama saja.
		if (frm._cng_sebelum_hapus || d.docstatus !== 0 || d.payment_type !== "Receive" || d.party_type !== "Customer")
			return;
		const p = cng_presisi(frm, "paid_amount");
		const total = flt(cng_total_sisa(frm), p);
		if (!flt(d.paid_amount) || flt(d.paid_amount, p) !== total) return;
		const kurs_ke = flt(d.target_exchange_rate) || 1;
		const otomatis = flt(d.paid_amount) * flt(d.source_exchange_rate) / kurs_ke;
		frm._cng_sebelum_hapus = {
			received_otomatis:
				d.paid_from_account_currency !== d.paid_to_account_currency &&
				Math.abs(flt(d.received_amount) - otomatis) < 0.01,
		};
	},
	references_remove(frm) {
		if (!frm._cng_sebelum_hapus) return;
		clearTimeout(frm._cng_timer_hapus);
		frm._cng_timer_hapus = setTimeout(async () => {
			const info = frm._cng_sebelum_hapus;
			frm._cng_sebelum_hapus = null;
			const d = frm.doc;
			const total = flt(cng_total_sisa(frm), cng_presisi(frm, "paid_amount"));
			if (total <= 0) return;
			await frm.set_value("paid_amount", total);
			await frappe.after_ajax();
			if (info.received_otomatis) {
				const kurs_ke = flt(d.target_exchange_rate) || 1;
				await frm.set_value(
					"received_amount",
					flt((total * flt(d.source_exchange_rate)) / kurs_ke, cng_presisi(frm, "received_amount"))
				);
				await frappe.after_ajax();
			}
		}, 300);
	},
});

// Baris Deductions or Loss (Add row): Cost Center diisi cost center default Company (CNG hanya punya Main - CNG),
// dan Amount diisi otomatis bila kelihatan apa yang perlu ditutup:
// - Difference Amount positif, misalnya customer membayar kurang dari tagihan karena dipotong biaya bank;
// - Pay dengan Unallocated Amount padahal ada dokumen yang dialokasikan, misalnya DP + biaya transfer: Paid Amount
//   dinaikkan sebesar biaya, Unallocated (dalam mata uang party) x kurs = biaya dalam rupiah.
// Akun tetap dipilih user (biaya bank 720002, atau akun lain seperti PPh 23 yang dipotong customer).
frappe.ui.form.on("Payment Entry Deduction", {
	async deductions_add(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		// Biaya transfer pada pembayaran biasanya baris sendiri di rekening koran: jurnal bank dipecah
		// (CNGPaymentEntry.add_bank_gl_entries). Penerimaan dicentang manual bila perlu.
		if (frm.doc.payment_type === "Pay") {
			await frappe.model.set_value(cdt, cdn, "cng_baris_bank_terpisah", 1);
		}
		if (!row.cost_center && frm.doc.company) {
			const { message } = await frappe.db.get_value("Company", frm.doc.company, "cost_center");
			if (message?.cost_center) await frappe.model.set_value(cdt, cdn, "cost_center", message.cost_center);
		}
		if (flt(row.amount)) return;
		const precision = frappe.meta.get_field_precision(frappe.meta.get_field(cdt, "amount"));
		let amount = 0;
		if (flt(frm.doc.difference_amount) > 0) {
			amount = flt(frm.doc.difference_amount, precision);
		} else if (
			frm.doc.payment_type === "Pay" &&
			flt(frm.doc.unallocated_amount) > 0 &&
			flt(frm.doc.total_allocated_amount) > 0
		) {
			amount = flt(flt(frm.doc.unallocated_amount) * flt(frm.doc.target_exchange_rate), precision);
		}
		if (amount) await frappe.model.set_value(cdt, cdn, "amount", amount);
	},
});
