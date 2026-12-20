// Tombol "Statement of Account" di form Customer dan Supplier: rekening koran party ini dengan saldo berjalan.
// Pengguna cukup memilih periode (dan mata uang); tombol membuka laporan General Ledger yang sudah terfilter ke
// party ini, menunggu datanya termuat, lalu membuka halaman Print dengan print format ERPNext "Statement of
// Account". Tanpa tombol ini pengguna harus mengatur filter sendiri dan memilih print format yang tepat.

const CNG_SOA_REPORT = "General Ledger";
const CNG_SOA_PRINT_FORMAT = "Statement of Account";

function cng_soa_tunggu_laporan(party, sebelumnya, sisa) {
	const qr = frappe.query_report;
	const siap =
		qr &&
		qr.report_name === CNG_SOA_REPORT &&
		qr.refreshed_at &&
		qr.refreshed_at !== sebelumnya &&
		(qr.get_filter_value("party") || []).includes(party) &&
		(!qr.last_ajax || qr.last_ajax.state?.() !== "pending");
	if (siap) {
		if (!qr.data?.length) {
			frappe.msgprint(__("No transactions in this period"));
			return;
		}
		qr.open_print_view({ print_format: CNG_SOA_PRINT_FORMAT });
		return;
	}
	if (sisa <= 0) return; // laporan tetap terbuka; pengguna bisa klik Print sendiri
	setTimeout(() => cng_soa_tunggu_laporan(party, sebelumnya, sisa - 1), 300);
}

function cng_soa_dialog(frm) {
	const party_type = frm.doctype;
	const company = frappe.defaults.get_user_default("Company");
	const company_currency = company ? frappe.get_doc(":Company", company)?.default_currency : null;
	const mata_uang = [...new Set([frm.doc.default_currency, company_currency].filter(Boolean))];

	const d = new frappe.ui.Dialog({
		title: __("Statement of Account"),
		fields: [
			{
				fieldname: "company",
				label: __("Company"),
				fieldtype: "Link",
				options: "Company",
				default: company,
				reqd: 1,
			},
			{ fieldtype: "Column Break" },
			{
				fieldname: "presentation_currency",
				label: __("Currency"),
				fieldtype: "Select",
				options: mata_uang,
				default: mata_uang[0],
				hidden: mata_uang.length < 2,
			},
			{ fieldtype: "Section Break" },
			{
				fieldname: "from_date",
				label: __("From Date"),
				fieldtype: "Date",
				default: frappe.datetime.year_start(),
				reqd: 1,
			},
			{ fieldtype: "Column Break" },
			{
				fieldname: "to_date",
				label: __("To Date"),
				fieldtype: "Date",
				default: frappe.datetime.get_today(),
				reqd: 1,
			},
		],
		primary_action_label: __("Print"),
		primary_action(v) {
			if (v.from_date > v.to_date) {
				frappe.msgprint(__("From Date cannot be greater than To Date"));
				return;
			}
			d.hide();
			const qr = frappe.query_report;
			const sebelumnya = qr?.report_name === CNG_SOA_REPORT ? qr.refreshed_at : null;
			const filters = {
				company: v.company,
				from_date: v.from_date,
				to_date: v.to_date,
				party_type: party_type,
				party: [frm.doc.name],
			};
			// Mata uang perusahaan = tampilan bawaan laporan; filter hanya dipasang untuk mata uang lain.
			if (v.presentation_currency && v.presentation_currency !== company_currency) {
				filters.presentation_currency = v.presentation_currency;
			}
			frappe.set_route("query-report", CNG_SOA_REPORT, filters);
			cng_soa_tunggu_laporan(frm.doc.name, sebelumnya, 100);
		},
	});
	d.show();
}

const cng_soa_handlers = {
	refresh(frm) {
		if (frm.is_new() || !frappe.model.can_print("GL Entry")) return;
		frm.add_custom_button(__("Statement of Account"), () => cng_soa_dialog(frm), __("View"));
	},
};

frappe.ui.form.on("Customer", cng_soa_handlers);
frappe.ui.form.on("Supplier", cng_soa_handlers);
