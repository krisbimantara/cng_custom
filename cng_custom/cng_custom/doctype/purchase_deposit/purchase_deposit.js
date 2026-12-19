// Purchase Deposit: pengajuan dari Purchase Order, persetujuan lewat workflow (Actions), lalu tombol Accounts:
// Pay Deposit, kemudian Settle → Receive Refund / Deduct from Purchase Invoice / Forfeit sampai Outstanding 0.
// Jurnalnya dibuat server (purchase_deposit.py), termasuk baris selisih kurs.
// Exchange Rate terisi kurs BI tanggal transaksi sejak draft; di dialog Pay / Refund kurs terisi kurs tanggal
// bayar, dan bila rekening Rupiah dipakai untuk deposit valas, nominal Rupiah-nya bisa diisi langsung.

const CNG_ROLE_ACCOUNTS = ["Accounts User", "Accounts Manager", "System Manager"];

function cng_mata_uang_co(frm) {
	return erpnext.get_currency(frm.doc.company) || "IDR";
}

function cng_valas(frm) {
	return frm.doc.currency && frm.doc.currency !== cng_mata_uang_co(frm);
}

function cng_ambil_kurs(frm, tanggal) {
	if (!cng_valas(frm)) return Promise.resolve(1);
	return frappe
		.xcall("erpnext.setup.utils.get_exchange_rate", {
			from_currency: frm.doc.currency,
			to_currency: cng_mata_uang_co(frm),
			transaction_date: tanggal || frappe.datetime.get_today(),
		})
		.then((r) => flt(r));
}

function cng_isi_kurs_form(frm) {
	if (frm.doc.docstatus !== 0 || !frm.doc.currency || !frm.doc.company) return;
	cng_ambil_kurs(frm, frm.doc.transaction_date).then((kurs) => {
		if (kurs) frm.set_value("exchange_rate", kurs);
	});
}

frappe.ui.form.on("Purchase Deposit", {
	setup(frm) {
		frm.set_query("purchase_order", () => ({
			filters: { docstatus: 1, status: ["not in", ["Completed", "Closed"]] },
		}));
	},

	onload(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.currency && !flt(frm.doc.exchange_rate)) cng_isi_kurs_form(frm);
	},

	currency: cng_isi_kurs_form,
	transaction_date: cng_isi_kurs_form,

	refresh(frm) {
		const doc = frm.doc;
		frm.toggle_display("exchange_rate", !doc.currency || cng_valas(frm));
		const accounts = CNG_ROLE_ACCOUNTS.some((r) => frappe.user.has_role(r));
		if (doc.docstatus !== 1 || !accounts) return;

		if (!doc.payment_journal_entry) {
			frm.add_custom_button(__("Pay Deposit"), () => cng_deposit_pay(frm)).addClass("btn-primary");
			return;
		}
		if (flt(doc.outstanding_amount) <= 0) return;
		const grup = __("Settle");
		frm.add_custom_button(__("Receive Refund"), () => cng_deposit_refund(frm), grup);
		frm.add_custom_button(__("Deduct from Purchase Invoice"), () => cng_deposit_deduct(frm), grup);
		frm.add_custom_button(__("Forfeit"), () => cng_deposit_forfeit(frm), grup);
	},
});

function cng_bank_query(frm) {
	return {
		filters: {
			company: frm.doc.company,
			is_group: 0,
			account_type: ["in", ["Bank", "Cash"]],
			account_currency: ["in", [frm.doc.currency, cng_mata_uang_co(frm)]],
		},
	};
}

function cng_deposit_call(frm, method, args, pesan) {
	frm.call({ doc: frm.doc, method, args, freeze: true, freeze_message: __("Creating Journal Entry...") }).then((r) => {
		if (!r.exc) {
			frappe.show_alert({ message: __("{0}: {1}", [pesan, r.message]), indicator: "green" });
			frm.reload_doc();
		}
	});
}

// Field bank + tanggal + kurs + nominal Rupiah untuk dialog Pay / Refund.
// cfg: { bank, tanggal, label_bank, label_tanggal, nilai: () => amount, kurs_awal }
function cng_field_bank(frm, cfg) {
	const co = cng_mata_uang_co(frm);
	return [
		{ fieldname: cfg.bank, fieldtype: "Link", options: "Account", label: cfg.label_bank, reqd: 1,
			default: cfg.bank_awal, get_query: () => cng_bank_query(frm),
			onchange() { cng_dialog_bank(frm, cfg); } },
		{ fieldname: cfg.tanggal, fieldtype: "Date", label: cfg.label_tanggal, default: frappe.datetime.get_today(), reqd: 1,
			onchange() {
				cng_ambil_kurs(frm, cfg.dialog.get_value(cfg.tanggal)).then((kurs) => {
					cfg.dialog.set_value("exchange_rate", kurs);
				});
			} },
		{ fieldname: "exchange_rate", fieldtype: "Float", precision: 9, label: __("Exchange Rate ({0} → {1})", [frm.doc.currency, co]),
			hidden: cng_valas(frm) ? 0 : 1,
			onchange() { cng_hitung_rupiah(frm, cfg); } },
		{ fieldname: "paid_amount", fieldtype: "Currency", options: co, label: __("Paid Amount ({0})", [co]), hidden: 1,
			description: __("Nominal Rupiah yang benar-benar keluar / masuk di rekening. Exchange Rate menyesuaikan."),
			onchange() {
				const d = cfg.dialog;
				const nilai = flt(cfg.nilai());
				const idr = flt(d.get_value("paid_amount"));
				if (d._cng_set || !nilai || !idr) return;
				const kurs = flt(idr / nilai, 9);
				if (Math.abs(kurs - flt(d.get_value("exchange_rate"))) > 1e-9) {
					d._cng_set = true;
					d.set_value("exchange_rate", kurs).then(() => (d._cng_set = false));
				}
			} },
	];
}

function cng_dialog_bank(frm, cfg) {
	const d = cfg.dialog;
	const bank = d.get_value(cfg.bank);
	if (!bank || !cng_valas(frm)) return d.set_df_property("paid_amount", "hidden", 1);
	frappe.db.get_value("Account", bank, "account_currency").then((r) => {
		const rupiah = r.message?.account_currency === cng_mata_uang_co(frm);
		d.set_df_property("paid_amount", "hidden", rupiah ? 0 : 1);
		if (rupiah) cng_hitung_rupiah(frm, cfg);
	});
}

function cng_hitung_rupiah(frm, cfg) {
	const d = cfg.dialog;
	if (d._cng_set || d.get_field("paid_amount").df.hidden) return;
	const idr = flt(flt(cfg.nilai()) * flt(d.get_value("exchange_rate")), 2);
	d._cng_set = true;
	d.set_value("paid_amount", idr).then(() => (d._cng_set = false));
}

function cng_buka_dialog_bank(frm, cfg, d) {
	cfg.dialog = d;
	d.show();
	const tanggal = d.get_value(cfg.tanggal);
	const kurs_doc = tanggal === frm.doc.transaction_date && flt(frm.doc.exchange_rate);
	(kurs_doc ? Promise.resolve(kurs_doc) : cng_ambil_kurs(frm, tanggal)).then((kurs) => {
		d.set_value("exchange_rate", kurs).then(() => cng_dialog_bank(frm, cfg));
	});
}

function cng_deposit_pay(frm) {
	const cfg = { bank: "paid_from", tanggal: "payment_date", label_bank: __("Paid From"), label_tanggal: __("Payment Date"),
		nilai: () => frm.doc.grand_total };
	const d = new frappe.ui.Dialog({
		title: __("Pay Deposit {0}", [format_currency(frm.doc.grand_total, frm.doc.currency)]),
		fields: [
			...cng_field_bank(frm, cfg),
			{ fieldname: "reference_no", fieldtype: "Data", label: __("Reference No") },
		],
		primary_action_label: __("Pay"),
		primary_action(v) {
			d.hide();
			cng_deposit_call(frm, "pay", v, __("Payment Journal Entry"));
		},
	});
	cng_buka_dialog_bank(frm, cfg, d);
}

function cng_deposit_refund(frm) {
	const cfg = { bank: "paid_to", tanggal: "posting_date", label_bank: __("Paid To"), label_tanggal: __("Posting Date"),
		bank_awal: frm.doc.paid_from, nilai: () => d.get_value("amount") };
	const d = new frappe.ui.Dialog({
		title: __("Receive Refund"),
		fields: [
			{ fieldname: "amount", fieldtype: "Currency", options: frm.doc.currency, label: __("Amount"), default: frm.doc.outstanding_amount, reqd: 1,
				onchange() { cng_hitung_rupiah(frm, cfg); } },
			...cng_field_bank(frm, cfg),
			{ fieldname: "reference_no", fieldtype: "Data", label: __("Reference No") },
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
		],
		primary_action_label: __("Submit"),
		primary_action(v) {
			d.hide();
			cng_deposit_call(frm, "receive_refund", v, __("Refund Journal Entry"));
		},
	});
	cng_buka_dialog_bank(frm, cfg, d);
}

function cng_deposit_deduct(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Deduct from Purchase Invoice"),
		fields: [
			{ fieldname: "purchase_invoice", fieldtype: "Link", options: "Purchase Invoice", label: __("Purchase Invoice"), reqd: 1,
				get_query: () => ({
					filters: { supplier: frm.doc.supplier, company: frm.doc.company, docstatus: 1, is_return: 0,
						outstanding_amount: [">", 0] },
				}),
				onchange() {
					const pi = d.get_value("purchase_invoice");
					if (!pi) return;
					frappe.db.get_value("Purchase Invoice", pi, ["outstanding_amount", "party_account_currency"]).then((r) => {
						const m = r.message || {};
						d.set_df_property("purchase_invoice", "description",
							__("Outstanding Amount: {0}", [format_currency(m.outstanding_amount, m.party_account_currency)]));
						if (m.party_account_currency === frm.doc.currency) {
							d.set_value("amount", Math.min(flt(frm.doc.outstanding_amount), flt(m.outstanding_amount)));
						}
					});
				} },
			{ fieldname: "amount", fieldtype: "Currency", options: frm.doc.currency, label: __("Amount"), default: frm.doc.outstanding_amount, reqd: 1 },
			{ fieldname: "posting_date", fieldtype: "Date", label: __("Posting Date"), default: frappe.datetime.get_today(), reqd: 1 },
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
		],
		primary_action_label: __("Submit"),
		primary_action(v) {
			d.hide();
			cng_deposit_call(frm, "deduct_from_invoice", v, __("Deduction Journal Entry"));
		},
	});
	d.show();
}

function cng_deposit_forfeit(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Forfeit Deposit"),
		fields: [
			{ fieldname: "amount", fieldtype: "Currency", options: frm.doc.currency, label: __("Amount"), default: frm.doc.outstanding_amount, reqd: 1 },
			{ fieldname: "posting_date", fieldtype: "Date", label: __("Posting Date"), default: frappe.datetime.get_today(), reqd: 1 },
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks"), description: __("Alasan deposit hangus."), reqd: 1 },
		],
		primary_action_label: __("Submit"),
		primary_action(v) {
			d.hide();
			cng_deposit_call(frm, "forfeit", v, __("Forfeit Journal Entry"));
		},
	});
	d.show();
}
