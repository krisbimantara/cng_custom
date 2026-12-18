// Pop-up notifikasi approval di pojok layar (selain di lonceng): ke penyetuju saat dokumen masuk Pending Approval,
// ke pembuat saat dokumennya Approved atau Rejected. Event dikirim overrides/approval.notifikasi_popup.
$(document).on("app_ready", () => {
	if (window.cng_approval_popup) return;
	window.cng_approval_popup = true;

	const GAYA = {
		"Pending Approval": { label: "Request for Approval", indicator: "blue" },
		Approved: { label: "Approved", indicator: "green" },
		Rejected: { label: "Rejected", indicator: "red" },
	};

	frappe.realtime.on("cng_approval_popup", (data) => {
		if (!data || !data.document_type || !data.document_name) return;
		const gaya = GAYA[data.state] || GAYA["Pending Approval"];
		const url = frappe.utils.get_form_link(data.document_type, data.document_name);
		const judul = frappe.utils.escape_html(data.judul || `${data.document_type} ${data.document_name}`);
		frappe.show_alert(
			{
				message: `<a href="${url}"><b>${__(gaya.label)}</b><br>${judul}</a>`,
				indicator: gaya.indicator,
			},
			20
		);
		frappe.utils.play_sound("alert");
	});
});
