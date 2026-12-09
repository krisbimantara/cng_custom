"""Hapus custom field Item.cng_jenis_output (Jenis Output: Produk/Residu), keputusan 9 Des 2026.

Residu hasil Crushing kini dikenali dari Item Group "Limbah" dan produk (flakes) dari "Barang Jadi"
(lihat overrides/stock_entry.py). Fixture field sudah dihapus dari app, tetapi field dan kolomnya tetap ada di
database site lama. Idempotent.
"""

import frappe

CUSTOM_FIELD = "Item-cng_jenis_output"


def execute():
	if frappe.db.exists("Custom Field", CUSTOM_FIELD):
		frappe.delete_doc("Custom Field", CUSTOM_FIELD, force=True, ignore_permissions=True)
		print(f"Custom Field {CUSTOM_FIELD} dihapus")
	frappe.clear_cache(doctype="Item")
