// Pop-up notifikasi approval: saat dokumen masuk Pending Approval, penyetuju yang sedang membuka ERPNext melihat
// pemberitahuan di pojok layar (selain di lonceng). Event dikirim overrides/approval.notifikasi_popup.
$(document).on("app_ready", () => {
	if (window.cng_approval_popup) return;
	window.cng_approval_popup = true;

	frappe.realtime.on("cng_approval_popup", (data) => {
		if (!data || !data.document_type || !data.document_name) return;
		const url = frappe.utils.get_form_link(data.document_type, data.document_name);
		const judul = frappe.utils.escape_html(data.judul || `${data.document_type} ${data.document_name}`);
		frappe.show_alert(
			{
				message: `<a href="${url}"><b>${__("Request for Approval")}</b><br>${judul}</a>`,
				indicator: "blue",
			},
			20
		);
		frappe.utils.play_sound("alert");
	});
});
