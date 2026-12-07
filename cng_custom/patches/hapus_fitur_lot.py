"""Bersihkan sisa fitur lot (Batch) dari database: CNG tidak memakai nomor lot (keputusan 7 Des 2026).

Kode, fixture, report Yield per Lot dan print format Delivery Note dengan Lot sudah dihapus dari app, tetapi
record-nya tetap ada di database site lama. Idempotent; dokumen Batch dan transaksi stok tidak disentuh.
Default print format Delivery Note diganti Packing List lewat fixture Property Setter.
"""

import frappe

CUSTOM_FIELDS = (
	"Batch-cng_dibuat_oleh",
	"Batch-cng_dibuat_oleh_doctype",
	"Batch-cng_lot_induk",
)
RECORDS = (
	("Report", "Yield per Lot"),
	("Print Format", "Delivery Note dengan Lot"),
)


def execute():
	for name in CUSTOM_FIELDS:
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
			print(f"Custom Field {name} dihapus")

	for doctype, name in RECORDS:
		if frappe.db.exists(doctype, name):
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True, ignore_missing=True)
			print(f"{doctype} {name} dihapus")

	# Print format yang dihapus tidak boleh tertinggal sebagai default (fixture memasang Packing List sesudah patch).
	frappe.db.delete(
		"Property Setter",
		{"doc_type": "Delivery Note", "property": "default_print_format", "value": "Delivery Note dengan Lot"},
	)
	frappe.clear_cache(doctype="Delivery Note")
