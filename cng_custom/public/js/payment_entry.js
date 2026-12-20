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
	validate(frm) {
		cng_cek_valas_lebih(frm);
	},
	refresh(frm) {
		cng_bungkus_get_outstanding(frm);
		cng_tombol_hitung_valas(frm);
		cng_tombol_jurnal_pembayaran(frm);
	},
	payment_type: cng_tombol_hitung_valas,
	party_type: cng_tombol_hitung_valas,
	paid_from_account_currency: cng_tombol_hitung_valas,
	paid_to_account_currency: cng_tombol_hitung_valas,
	cng_hitung_valas: (frm) => cng_hitung_valas(frm),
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

// Accounts: piutang valas (mis. USD) dibayar customer ke rekening IDR, dan customer tidak menyebut berapa valas yang
// dilunasi. Tombol "Hitung USD dari Rupiah" mengisi Paid Amount = Received Amount (IDR) ÷ Source Exchange Rate,
// lalu ERPNext membagi ulang alokasi ke invoice (pembayaran sebagian) dan menghitung baris selisih kurs.
// Sengaja tombol, bukan otomatis: untuk pelunasan penuh Paid Amount harus tetap sisa invoice, dan dari angka Rupiah
// saja sistem tidak bisa membedakan pelunasan penuh berkurs lain dengan pembayaran sebagian.
function cng_bisa_hitung_valas(frm) {
	const d = frm.doc;
	const rupiah = d.company && frappe.get_doc(":Company", d.company)?.default_currency;
	return (
		d.docstatus === 0 &&
		d.payment_type === "Receive" &&
		d.party_type === "Customer" &&
		!!rupiah &&
		!!d.paid_from_account_currency &&
		d.paid_from_account_currency !== rupiah &&
		d.paid_to_account_currency === rupiah
	);
}

// Tombolnya field Button cng_hitung_valas (Custom Field, tepat di bawah Received Amount), hanya tampil pada kasus di
// atas; labelnya mengikuti mata uang piutang (Hitung USD/EUR/SGD dari Rupiah).
function cng_tombol_hitung_valas(frm) {
	const bisa = cng_bisa_hitung_valas(frm);
	cng_petunjuk_paid_amount(frm, bisa);
	if (!frm.fields_dict.cng_hitung_valas) return;
	if (bisa) {
		const label = __("Hitung {0} dari Rupiah", [frm.doc.paid_from_account_currency]);
		if (frm.fields_dict.cng_hitung_valas.df.label !== label) frm.set_df_property("cng_hitung_valas", "label", label);
	}
	frm.toggle_display("cng_hitung_valas", bisa);
}

// Petunjuk di bawah Paid Amount pada kasus yang sama dengan tombol di atas. Paid Amount sengaja tidak dikunci:
// untuk pelunasan penuh Paid Amount harus tetap sisa invoice, dan bila nota bank menyebut jumlah valas user perlu
// bisa mengetiknya.
function cng_petunjuk_paid_amount(frm, tampil) {
	const valas = frm.doc.paid_from_account_currency;
	const teks = tampil
		? __(
				"Customer tidak menyebut jumlah {0}? Isi Received Amount (IDR) dan Source Exchange Rate, lalu tekan tombol <b>Hitung {0} dari Rupiah</b> di bawah Received Amount. Untuk pelunasan penuh, biarkan Paid Amount sesuai sisa invoice.",
				[valas]
		  )
		: "";
	if ((frm.fields_dict.paid_amount?.df.description || "") === teks) return;
	frm.set_df_property("paid_amount", "description", teks);
}

// Accounts: Get Outstanding Invoices mengisi jumlah pembayaran dengan total sisa semua invoice yang diambil. Bila
// baris invoice dihapus, jumlah itu ikut turun ke total sisa invoice yang tersisa. Berlaku untuk penerimaan dari
// Customer (Receive) dan pembayaran ke Supplier/Employee (Pay). Sisa invoice dicatat dalam mata uang akun party:
// pada Receive itu Paid Amount (akun Paid From), pada Pay itu Received Amount (akun Paid To). Hanya diubah bila
// jumlah itu masih sama dengan total sebelum baris dihapus; jumlah yang diketik user atau hasil tombol Hitung USD
// dari Rupiah tidak diubah. Sisi lainnya (beda mata uang) ikut dihitung ulang hanya bila masih hasil konversi kurs.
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

// Field jumlah dalam mata uang party, field di sisi bank, dan pengali kurs party → bank.
function cng_sisi_pembayaran(frm) {
	const d = frm.doc;
	const kurs_dari = flt(d.source_exchange_rate) || 1;
	const kurs_ke = flt(d.target_exchange_rate) || 1;
	if (d.payment_type === "Receive" && d.party_type === "Customer")
		return { party: "paid_amount", lawan: "received_amount", kurs: kurs_dari / kurs_ke };
	if (d.payment_type === "Pay" && ["Supplier", "Employee"].includes(d.party_type))
		return { party: "received_amount", lawan: "paid_amount", kurs: kurs_ke / kurs_dari };
	return null;
}

// Pay ke Supplier/Employee beda mata uang (mis. invoice USD dibayar dari bank IDR): Get Outstanding Invoices
// bawaan ERPNext mengisi Paid Amount (mata uang bank) dengan total sisa invoice dalam mata uang party, jadi
// USD 1.000 tercatat Rp 1.000. Setelah invoice diambil, total sisa dipindah ke Received Amount (mata uang party)
// dan Paid Amount dihitung dari kurs. Hanya bila Paid Amount kosong sebelum Get Outstanding Invoices.
function cng_bungkus_get_outstanding(frm) {
	const asli = frm.events.get_outstanding_documents;
	if (!asli || asli._cng) return;
	const bungkus = function (frm, ...args) {
		const kosong = !flt(frm.doc.paid_amount);
		const hasil = asli(frm, ...args);
		if (kosong && hasil && hasil.then) hasil.then(() => cng_isi_pay_valas(frm));
		return hasil;
	};
	bungkus._cng = true;
	frm.events.get_outstanding_documents = bungkus;
}

async function cng_isi_pay_valas(frm) {
	const d = frm.doc;
	if (d.payment_type !== "Pay" || !["Supplier", "Employee"].includes(d.party_type)) return;
	if (d.paid_from_account_currency === d.paid_to_account_currency) return;
	await frappe.after_ajax();
	const total = flt(cng_total_sisa(frm), cng_presisi(frm, "received_amount"));
	// Pastikan Paid Amount memang hasil isian bawaan (total sisa), bukan angka lain.
	if (total <= 0 || flt(d.paid_amount, cng_presisi(frm, "paid_amount")) !== flt(total, cng_presisi(frm, "paid_amount")))
		return;
	const kurs = (flt(d.target_exchange_rate) || 1) / (flt(d.source_exchange_rate) || 1);
	await frm.set_value("received_amount", total);
	await frappe.after_ajax();
	await frm.set_value("paid_amount", flt(total * kurs, cng_presisi(frm, "paid_amount")));
	await frappe.after_ajax();
}

frappe.ui.form.on("Payment Entry Reference", {
	before_references_remove(frm) {
		const d = frm.doc;
		// Hapus beberapa baris sekaligus memicu event ini per baris: catat keadaan sebelum baris pertama saja.
		if (frm._cng_sebelum_hapus || d.docstatus !== 0) return;
		const sisi = cng_sisi_pembayaran(frm);
		if (!sisi) return;
		const jumlah = flt(d[sisi.party], cng_presisi(frm, sisi.party));
		if (!jumlah || jumlah !== flt(cng_total_sisa(frm), cng_presisi(frm, sisi.party))) return;
		const beda_mata_uang = d.paid_from_account_currency !== d.paid_to_account_currency;
		frm._cng_sebelum_hapus = {
			sisi,
			lawan_otomatis: beda_mata_uang && Math.abs(flt(d[sisi.lawan]) - jumlah * sisi.kurs) < 0.01,
		};
	},
	references_remove(frm) {
		if (!frm._cng_sebelum_hapus) return;
		clearTimeout(frm._cng_timer_hapus);
		frm._cng_timer_hapus = setTimeout(async () => {
			const { sisi, lawan_otomatis } = frm._cng_sebelum_hapus;
			frm._cng_sebelum_hapus = null;
			const d = frm.doc;
			const total = flt(cng_total_sisa(frm), cng_presisi(frm, sisi.party));
			if (total <= 0) return;
			if (d.paid_from_account_currency === d.paid_to_account_currency) {
				// Satu mata uang: Paid Amount yang diubah, ERPNext menyamakan Received Amount.
				await frm.set_value("paid_amount", total);
				await frappe.after_ajax();
				return;
			}
			await frm.set_value(sisi.party, total);
			await frappe.after_ajax();
			if (lawan_otomatis) {
				await frm.set_value(sisi.lawan, flt(total * sisi.kurs, cng_presisi(frm, sisi.lawan)));
				await frappe.after_ajax();
			}
		}, 300);
	},
});

async function cng_hitung_valas(frm) {
	const d = frm.doc;
	const valas = d.paid_from_account_currency;
	const rupiah = d.paid_to_account_currency;
	const kurs = flt(d.source_exchange_rate);
	if (!flt(d.received_amount) || !kurs) {
		frappe.msgprint(__("Isi Received Amount ({0}) dan Source Exchange Rate dulu.", [rupiah]));
		return;
	}
	const presisi = frappe.meta.get_field_precision(frappe.meta.get_field("Payment Entry", "paid_amount"), d);
	const jumlah = flt(flt(d.received_amount) / kurs, presisi);
	await frm.set_value("paid_amount", jumlah);
	await frappe.after_ajax();

	const sisa = cng_sisa_positif(frm);
	frappe.show_alert(
		{
			message: __("Paid Amount = {0} ÷ {1} = {2}", [
				format_currency(d.received_amount, rupiah),
				format_number(kurs, null, 4),
				format_currency(jumlah, valas),
			]),
			indicator: "green",
		},
		7
	);
	frm._cng_valas_lebih = null;
	if (sisa && jumlah > flt(sisa, presisi)) {
		// Dicatat supaya Save ditolak selama Paid Amount masih hasil tombol ini (lihat cng_cek_valas_lebih).
		frm._cng_valas_lebih = jumlah;
		frappe.msgprint({
			title: __("Melebihi sisa invoice"),
			indicator: "red",
			message: cng_pesan_valas_lebih(jumlah, sisa, valas),
		});
	}
}

function cng_sisa_positif(frm) {
	return (frm.doc.references || []).reduce((s, r) => s + Math.max(flt(r.outstanding_amount), 0), 0);
}

function cng_pesan_valas_lebih(jumlah, sisa, valas) {
	return __(
		"Hasil hitung {0} lebih besar dari sisa invoice {1}. Payment Entry tidak bisa disimpan selama Paid Amount melebihi sisa invoice. Periksa Received Amount dan Source Exchange Rate, tambahkan invoice lewat Get Outstanding Invoices, atau bila maksudnya pelunasan penuh, isi Paid Amount dengan sisa invoice.",
		[format_currency(jumlah, valas), format_currency(sisa, valas)]
	);
}

// Save ditolak bila Paid Amount masih sama dengan hasil tombol Hitung yang melebihi sisa invoice. Paid Amount yang
// diketik user (berbeda dari hasil tombol) tidak dicek: kelebihan itu boleh menjadi uang muka (Unallocated Amount).
function cng_cek_valas_lebih(frm) {
	const hasil = frm._cng_valas_lebih;
	if (hasil == null) return;
	const d = frm.doc;
	const presisi = cng_presisi(frm, "paid_amount");
	if (!cng_bisa_hitung_valas(frm) || flt(d.paid_amount, presisi) !== flt(hasil, presisi)) {
		frm._cng_valas_lebih = null;
		return;
	}
	const sisa = cng_sisa_positif(frm);
	if (!sisa || flt(d.paid_amount, presisi) <= flt(sisa, presisi)) return;
	frappe.throw({
		title: __("Melebihi sisa invoice"),
		message: cng_pesan_valas_lebih(d.paid_amount, sisa, d.paid_from_account_currency),
	});
}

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
