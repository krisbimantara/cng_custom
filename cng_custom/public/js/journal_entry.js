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

// Dropdown Quick Entry: Quick Journal Entry (tombol Quick Entry bawaan ERPNext) dan Deduct Employee Advance, yang
// mengisi baris potongan kasbon karyawan lengkap dengan Party dan Reference (lihat cng_custom/kasbon.py).
function cng_quick_entry_group(frm) {
	if (frm.doc.docstatus !== 0 || frm.doc.reversal_of || frm.doc.is_system_generated) return;

	const group = __("Quick Entry");
	if (frm.is_new()) {
		frm.remove_custom_button(group);
		frm.add_custom_button(__("Quick Journal Entry"), () => erpnext.journal_entry.quick_entry(frm), group);
	}
	if (frm.perm[0]?.write) {
		frm.add_custom_button(__("Deduct Employee Advance"), () => cng_confirm_deduct_advance(frm), group);
	}
}

function cng_confirm_deduct_advance(frm) {
	if (!frm.doc.company || !frm.doc.posting_date) {
		frappe.msgprint(__("Isi Company dan Posting Date terlebih dahulu."));
		return;
	}
	frappe.confirm(
		__(
			"Tombol ini sebaiknya digunakan hanya untuk <b>memotong kasbon karyawan</b>, misalnya di jurnal gaji. Untuk mencatat pemberian kasbon baru, isi barisnya langsung di tabel Accounting Entries.<br><br>Lanjutkan?"
		),
		() => cng_deduct_advance(frm),
		null,
		__("Lanjutkan"),
		__("Batal")
	);
}

const cng_is_deduction = (row, adv) =>
	row.reference_type === "Journal Entry" &&
	row.reference_name === adv.reference_name &&
	row.account === adv.account &&
	row.party === adv.employee;

async function cng_deduct_advance(frm) {
	const { message: advances = [] } = await frappe.call({
		method: "cng_custom.kasbon.kasbon_bersisa",
		args: { company: frm.doc.company, posting_date: frm.doc.posting_date },
		freeze: true,
	});
	if (!advances.length) {
		frappe.msgprint(__("Tidak ada kasbon karyawan yang masih bersisa."));
		return;
	}

	// Potongan yang sudah ada di jurnal ini ditampilkan lagi, jadi tombol bisa dipakai ulang untuk mengubahnya.
	const data = advances.map((adv, i) => ({
		...adv,
		idx: i + 1,
		name: `adv-${i + 1}`,
		employee_label: adv.employee_name || adv.employee,
		deduction: (frm.doc.accounts || [])
			.filter((row) => cng_is_deduction(row, adv))
			.reduce((sum, row) => sum + flt(row.credit_in_account_currency), 0),
	}));

	const column = (fieldname, label, fieldtype, columns, extra = {}) => ({
		fieldname,
		label,
		fieldtype,
		columns,
		in_list_view: 1,
		read_only: 1,
		...extra,
	});
	const money = { options: "account_currency" };
	const dialog = new frappe.ui.Dialog({
		title: __("Deduct Employee Advance"),
		size: "extra-large",
		fields: [
			{
				fieldtype: "HTML",
				fieldname: "help",
				options: `<p class="text-muted">${__(
					"Isi Deduction Amount pada kasbon yang dipotong. Baris yang dibiarkan 0 tidak dimasukkan ke jurnal."
				)}</p>`,
			},
			{
				fieldtype: "Table",
				fieldname: "advances",
				cannot_add_rows: true,
				cannot_delete_rows: true,
				in_place_edit: true,
				data,
				fields: [
					column("employee_label", __("Employee"), "Data", 2),
					column("reference_name", __("Advance No."), "Data", 2),
					column("remark", __("Remark"), "Data", 2),
					column("outstanding", __("Outstanding"), "Currency", 2, money),
					column("deduction", __("Deduction Amount"), "Currency", 2, { ...money, read_only: 0 }),
				],
			},
		],
		primary_action_label: __("Add to Journal"),
		primary_action() {
			const rows = dialog.fields_dict.advances.grid.get_data();
			const over = rows.find((r) => flt(r.deduction) < 0 || flt(r.deduction - r.outstanding, 2) > 0);
			if (over) {
				frappe.msgprint({
					title: __("Potongan Tidak Sesuai"),
					indicator: "red",
					message: __("Potongan {0} ({1}) harus antara 0 dan sisa kasbonnya, {2}.", [
						frappe.utils.escape_html(over.employee_label).bold(),
						over.reference_name,
						format_currency(over.outstanding, over.account_currency),
					]),
				});
				return;
			}
			if (!rows.some((r) => flt(r.deduction) > 0) && !data.some((r) => cng_has_deduction(frm, r))) {
				frappe.msgprint(__("Isi Deduction Amount minimal pada satu kasbon."));
				return;
			}
			dialog.hide();
			cng_apply_deductions(frm, rows);
		},
	});
	// Yang menentukan hanya Deduction Amount, jadi kotak centang bawaan tabel disembunyikan.
	dialog.$body.append(
		`<style>.cng-deduct-advance .row-check { display: none !important; }
		.cng-deduct-advance .form-grid { overflow-x: hidden; }</style>`
	);
	dialog.$wrapper.addClass("cng-deduct-advance");
	dialog.show();
}

const cng_has_deduction = (frm, adv) => (frm.doc.accounts || []).some((row) => cng_is_deduction(row, adv));

function cng_apply_deductions(frm, rows) {
	// Baris kosong bawaan form baru dan potongan lama dibuang dulu, lalu potongan diisi ulang dari dialog.
	(frm.doc.accounts || [])
		.filter(
			(row) =>
				(!row.account && !row.party && !flt(row.debit) && !flt(row.credit)) ||
				rows.some((adv) => cng_is_deduction(row, adv))
		)
		.forEach((row) => frappe.model.clear_doc(row.doctype, row.name));

	const deducted = rows.filter((adv) => flt(adv.deduction) > 0);
	for (const adv of deducted) {
		frm.add_child("accounts", {
			account: adv.account,
			account_type: "Receivable",
			account_currency: adv.account_currency,
			exchange_rate: 1,
			party_type: "Employee",
			party: adv.employee,
			credit_in_account_currency: flt(adv.deduction),
			credit: flt(adv.deduction),
			reference_type: "Journal Entry",
			reference_name: adv.reference_name,
		});
	}
	frm.refresh_field("accounts");
	frm.cscript.update_totals(frm.doc);
	frm.dirty();
	frappe.show_alert({
		message: __("{0} baris potongan kasbon diisi. Sesuaikan nominal baris Bank/Kas.", [deducted.length]),
		indicator: "green",
	});
}

frappe.ui.form.on("Journal Entry", {
	onload: cng_filter_entry_types,
	refresh(frm) {
		cng_filter_entry_types(frm);
		cng_quick_entry_group(frm);
	},
});
