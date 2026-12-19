"""Semua angka desimal ditampilkan dan dibulatkan 2 digit di belakang koma.

Float Precision dan Currency Precision di System Settings jadi 2. Field yang tadinya
punya presisi sendiri (rate barang pembelian 3 digit, Ongkos per Kg 4 digit) ikut
diturunkan ke 2 lewat fixtures. Field bawaan ERPNext berpresisi 9 (kurs, faktor
konversi UOM) tidak diubah supaya perhitungan kurs dan konversi satuan tetap akurat.
"""

import frappe


def execute():
	for field in ("float_precision", "currency_precision"):
		frappe.db.set_single_value("System Settings", field, "2")
		# get_field_precision membaca tabDefaultValue; System Settings.on_update hanya
		# menyalin field yang berubah, jadi default ditulis langsung di sini.
		frappe.db.set_default(field, "2")
	frappe.clear_cache()
