"""Hapus custom field Keterangan Barang (cng_keterangan_item) di tabel item pembelian, keputusan 10 Des 2026.

Fitur Keterangan Barang wajib untuk item 100000 dihapus bersama validasi dan penggantian Item Name di cetakan
(overrides/pembelian.py). Fixture field sudah dihapus dari app, tetapi field dan kolomnya tetap ada di database site
lama. Idempotent.
"""

import frappe

DOCTYPES = [
	"Material Request Item",
	"Supplier Quotation Item",
	"Purchase Order Item",
	"Purchase Receipt Item",
	"Purchase Invoice Item",
]


def execute():
	for dt in DOCTYPES:
		name = f"{dt}-cng_keterangan_item"
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
			print(f"Custom Field {name} dihapus")
		frappe.clear_cache(doctype=dt)
