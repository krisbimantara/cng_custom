// Purchase Invoice: info bila supplier masih punya Purchase Deposit yang sudah dibayar dan belum selesai, supaya
// Accounts ingat memotongnya (Purchase Deposit → Settle → Deduct from Purchase Invoice) sebelum membayar.
frappe.ui.form.on("Purchase Invoice", {
	refresh(frm) {
		const doc = frm.doc;
		if (!doc.supplier || doc.is_return || doc.docstatus === 2) return;
		if (!frappe.model.can_read("Purchase Deposit")) return;
		frappe.xcall("cng_custom.cng_custom.doctype.purchase_deposit.purchase_deposit.deposit_terbuka", {
			supplier: doc.supplier,
			company: doc.company,
		}).then((rows) => {
			if (!rows || !rows.length || frm.doc.name !== doc.name) return;
			const daftar = rows
				.map((r) => `<a href="/app/purchase-deposit/${encodeURIComponent(r.name)}">${frappe.utils.escape_html(r.name)}</a>`
					+ ` (${format_currency(r.outstanding_amount, r.currency)})`)
				.join(", ");
			frm.dashboard.set_headline_alert(
				__("Supplier ini punya Purchase Deposit yang belum selesai: {0}. Bila supplier memotongnya dari invoice ini, proses dari dokumen depositnya.", [daftar]),
				"yellow"
			);
		});
	},
});
