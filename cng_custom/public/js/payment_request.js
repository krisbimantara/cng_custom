// DP lewat Payment Request (keputusan 11 Des 2026). ERPNext hanya menampilkan Create Payment Entry untuk Payment
// Request Outward (DP ke supplier): Inward dirancang dibayar customer lewat payment gateway, lalu Payment Entry
// dibuat otomatis. CNG tidak memakai gateway, jadi Accounts juga membuat Payment Entry DP penjualan dari Payment
// Request Inward. Method server-nya sama (make_payment_entry) dan sudah mendukung Inward.
// Email Payment Request tidak dipakai (lihat overrides/payment_request.py): tombol Resend Payment Email disembunyikan.

frappe.ui.form.on("Payment Request", {
	refresh(frm) {
		frm.remove_custom_button(__("Resend Payment Email"));

		if (
			frm.doc.docstatus === 1 &&
			frm.doc.payment_request_type === "Inward" &&
			["Requested", "Partially Paid"].includes(frm.doc.status) &&
			frappe.model.can_create("Payment Entry")
		) {
			frm.add_custom_button(
				__("Create Payment Entry"),
				() => {
					frappe.call({
						method: "erpnext.accounts.doctype.payment_request.payment_request.make_payment_entry",
						args: { docname: frm.doc.name },
						freeze: true,
						callback(r) {
							if (!r.exc) {
								frappe.model.sync(r.message);
								frappe.set_route("Form", r.message.doctype, r.message.name);
							}
						},
					});
				},
				null,
				"primary"
			);
		}
	},
});
