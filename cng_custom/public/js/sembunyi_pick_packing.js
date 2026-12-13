// Pick List dan Packing Slip tidak dipakai CNG: tanpa lot/batch, dan data kemasan/berat dicatat di tab Kontainer
// Delivery Note. Menunya disembunyikan lewat Custom Sidebar Stock; di sini tombol Create / Get Items From yang membuka
// keduanya (Sales Order, Delivery Note, Material Request) tidak ditambahkan. Dokumen tetap bisa dibuka lewat URL.
if (!window.cng_saring_tombol) {
	const disembunyikan = ["Pick List", "Packing Slip"];

	window.cng_saring_tombol = (frm) => {
		if (frm.cng_tombol_disaring) return;
		frm.cng_tombol_disaring = true;
		const label = disembunyikan.map((l) => __(l));
		const asli = frm.add_custom_button.bind(frm);
		frm.add_custom_button = (lbl, fn, group, type) => {
			if (group && label.includes(lbl)) return;
			return asli(lbl, fn, group, type);
		};
	};

	for (const dt of ["Sales Order", "Delivery Note", "Material Request"]) {
		frappe.ui.form.on(dt, { setup: window.cng_saring_tombol });
	}
}
